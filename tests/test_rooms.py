"""Leaving, reconnecting and host controls, tested through a real server and websocket clients."""

import asyncio
import json

import pytest
from websockets.asyncio.client import ClientConnection, connect
from websockets.asyncio.server import serve

import server


@pytest.fixture(autouse=True)
def empty_rooms():
    server.rooms.clear()
    yield
    server.rooms.clear()


class Client:
    def __init__(self, connection: ClientConnection):
        self.connection = connection
        self.room = ""
        self.token = ""

    async def send(self, **message) -> None:
        await self.connection.send(json.dumps(message))

    async def next(self, kind: str) -> dict:
        """The next message of this type, skipping the others."""
        while True:
            message = json.loads(await asyncio.wait_for(self.connection.recv(), timeout=2))
            if message["type"] == kind:
                return message

    async def latest_state(self) -> dict:
        """Let the server settle, then return the newest state this client was sent."""
        state = await self.next("state")
        while True:
            try:
                raw = await asyncio.wait_for(self.connection.recv(), timeout=0.1)
            except TimeoutError:
                return state
            message = json.loads(raw)
            if message["type"] == "state":
                state = message


def run_with_server(scenario):
    """Run scenario(open_client) against a fresh server on a free port."""

    async def main():
        async with serve(server.handle_connection, "127.0.0.1", 0) as running:
            port = running.sockets[0].getsockname()[1]
            clients = []

            async def open_client(**join_message) -> Client:
                client = Client(await connect(f"ws://127.0.0.1:{port}/ws"))
                clients.append(client)
                await client.send(**join_message)
                joined = await client.next("joined")
                client.room, client.token = joined["room"], joined["token"]
                return client

            try:
                await scenario(open_client)
            finally:
                for client in clients:
                    await client.connection.close()

    asyncio.run(main())


async def two_player_room(open_client) -> tuple[Client, Client]:
    host = await open_client(type="create", player_count=2, name="Host")
    guest = await open_client(type="join", room=host.room, name="Guest")
    return host, guest


def test_leaving_frees_the_seat_and_someone_else_can_take_it():
    async def scenario(open_client):
        host, guest = await two_player_room(open_client)
        await guest.send(type="leave")
        assert (await guest.next("removed"))["message"] == "You left the room."

        state = await host.latest_state()
        assert [p["name"] for p in state["players"]] == ["Host"]
        assert state["game"] is None

        newcomer = await open_client(type="join", room=host.room, name="Newcomer")
        state = await newcomer.latest_state()
        assert state["you"] == 1
        assert state["game"] is not None

    run_with_server(scenario)


def test_disconnecting_keeps_the_seat_for_a_rejoin():
    async def scenario(open_client):
        host, guest = await two_player_room(open_client)
        await guest.connection.close()

        state = await host.latest_state()
        assert [p["connected"] for p in state["players"]] == [True, False]
        assert state["game"] is not None

        back = await open_client(type="join", room=host.room, token=guest.token)
        state = await back.latest_state()
        assert state["you"] == 1
        assert state["players"][1]["name"] == "Guest"

    run_with_server(scenario)


def test_host_can_kick_and_others_cannot():
    async def scenario(open_client):
        host, guest = await two_player_room(open_client)
        await guest.send(type="kick", seat=0)
        assert (await guest.next("error"))["message"] == "Only the host can do that."

        await host.send(type="kick", seat=0)
        assert "kick yourself" in (await host.next("error"))["message"]

        await host.send(type="kick", seat=1)
        assert (await guest.next("removed"))["message"] == "The host removed you from the room."
        state = await host.latest_state()
        assert len(state["players"]) == 1

    run_with_server(scenario)


def test_host_leaving_passes_host_to_next_player():
    async def scenario(open_client):
        host = await open_client(type="create", player_count=4, name="Host")
        second = await open_client(type="join", room=host.room, name="Second")
        third = await open_client(type="join", room=host.room, name="Third")
        await host.send(type="leave")

        state = await second.latest_state()
        assert [p["name"] for p in state["players"]] == ["Second", "Third"]
        assert state["host"] == 0 and state["you"] == 0

        await second.send(type="kick", seat=1)
        assert (await third.next("removed"))["message"] == "The host removed you from the room."

    run_with_server(scenario)


def test_walls_are_sent_with_the_seat_that_placed_them():
    async def scenario(open_client):
        host, guest = await two_player_room(open_client)
        await host.latest_state()
        await host.send(type="move", row=7, col=4)
        await guest.latest_state()
        await guest.send(type="wall", row=2, col=2, orientation="h")
        state = await host.latest_state()
        assert state["game"]["walls"] == [{"row": 2, "col": 2, "orientation": "h", "player": 1}]
        assert state["players"][1]["color"]

    run_with_server(scenario)


def test_host_restarts_a_running_game():
    async def scenario(open_client):
        host, guest = await two_player_room(open_client)
        await host.latest_state()
        await host.send(type="move", row=7, col=4)
        assert (await guest.latest_state())["game"]["pawns"][0] == [7, 4]

        await guest.send(type="restart")
        assert (await guest.next("error"))["message"] == "Only the host can do that."

        await host.send(type="restart")
        state = await guest.latest_state()
        assert state["game"]["pawns"][0] == [8, 4]

    run_with_server(scenario)


def test_ending_the_room_sends_everyone_away_and_deletes_it():
    async def scenario(open_client):
        host, guest = await two_player_room(open_client)
        await host.send(type="end_room")
        assert (await host.next("removed"))["message"] == "The host ended the room."
        assert (await guest.next("removed"))["message"] == "The host ended the room."
        assert host.room not in server.rooms

    run_with_server(scenario)


def test_room_is_deleted_when_the_last_player_leaves():
    async def scenario(open_client):
        host = await open_client(type="create", player_count=2, name="Host")
        await host.send(type="leave")
        await host.next("removed")
        assert host.room not in server.rooms

    run_with_server(scenario)


def test_host_passes_to_a_connected_player_over_an_offline_one():
    room = server.Room("ABCD", 4)
    host, offline, online = (server.Player(str(i), str(i), "#000000", None) for i in range(3))
    host.connection = online.connection = object()
    room.players = [host, offline, online]
    room.host = host
    room.remove_player(host)
    assert room.host is online
