"""Quoridor server: serves the web page and runs games over websockets.

Run with:  python server.py            (listens on 0.0.0.0:8000)
"""

import argparse
import asyncio
import io
import json
import re
import secrets
import socket
from dataclasses import dataclass, field
from http import HTTPStatus
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import segno

from websockets.asyncio.server import ServerConnection, broadcast, serve
from websockets.datastructures import Headers
from websockets.exceptions import ConnectionClosed
from websockets.http11 import Request, Response

from game import Game, IllegalAction, Wall

INDEX_HTML = Path(__file__).parent / "static" / "index.html"
ROOM_CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
ROOM_CODE_LENGTH = 4
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "[::1]"}
MAX_NAME_LENGTH = 20
MAX_IMAGE_URL_LENGTH = 1000
COLOR_PATTERN = re.compile(r"^#[0-9a-fA-F]{6}$")
DEFAULT_COLORS = ("#e63946", "#457b9d", "#2a9d8f", "#f4a261")


class ClientError(Exception):
    """A request we refuse. The message is shown to the player."""


@dataclass
class Player:
    token: str
    name: str
    color: str
    image: str | None
    connection: ServerConnection | None = None


@dataclass
class Room:
    code: str
    player_count: int
    players: list[Player] = field(default_factory=list)
    game: Game | None = None
    games_played: int = 0

    def is_full(self) -> bool:
        return len(self.players) == self.player_count

    def start_game(self) -> None:
        first_player = self.games_played % self.player_count
        self.game = Game(self.player_count, first_player)
        self.games_played += 1

    def state_for(self, seat: int) -> dict:
        return {
            "type": "state",
            "room": self.code,
            "player_count": self.player_count,
            "you": seat,
            "players": [
                {"name": p.name, "color": p.color, "image": p.image, "connected": p.connection is not None}
                for p in self.players
            ],
            "game": self.game.to_dict(seat) if self.game is not None else None,
        }

    def send_state_to_everyone(self) -> None:
        for seat, player in enumerate(self.players):
            if player.connection is None:
                continue
            broadcast([player.connection], json.dumps(self.state_for(seat)))


rooms: dict[str, Room] = {}


def new_room_code() -> str:
    while True:
        code = "".join(secrets.choice(ROOM_CODE_ALPHABET) for _ in range(ROOM_CODE_LENGTH))
        if code not in rooms:
            return code


def clean_profile(message: dict, seat: int, taken_colors: set[str]) -> tuple[str, str, str | None]:
    name = str(message.get("name") or "").strip()[:MAX_NAME_LENGTH] or f"Player {seat + 1}"

    color = str(message.get("color") or "").lower()
    is_usable_color = COLOR_PATTERN.match(color) and color not in taken_colors
    if not is_usable_color:
        color = next(c for c in DEFAULT_COLORS if c not in taken_colors)

    image = str(message.get("image") or "").strip()
    is_web_image = image.startswith(("http://", "https://")) and len(image) <= MAX_IMAGE_URL_LENGTH
    return name, color, image if is_web_image else None


def create_room(message: dict) -> Room:
    player_count = message.get("player_count")
    if player_count not in (2, 3, 4):
        raise ClientError("A game is for 2, 3 or 4 players.")
    room = Room(code=new_room_code(), player_count=player_count)
    rooms[room.code] = room
    return room


def take_seat(room: Room, message: dict, connection: ServerConnection) -> int:
    """Seat the connection in the room, reclaiming an earlier seat when the token matches."""
    token = message.get("token")
    for seat, player in enumerate(room.players):
        if token and player.token == token:
            if player.connection is not None:
                asyncio.ensure_future(player.connection.close(reason="Opened in another tab"))
            player.connection = connection
            return seat

    if room.is_full():
        raise ClientError("This room is full.")
    seat = len(room.players)
    taken_colors = {player.color for player in room.players}
    name, color, image = clean_profile(message, seat, taken_colors)
    room.players.append(Player(secrets.token_urlsafe(16), name, color, image, connection))
    if room.is_full():
        room.start_game()
    return seat


def apply_action(room: Room, seat: int, message: dict) -> None:
    kind = message.get("type")
    if kind == "rematch":
        is_game_over = room.game is not None and room.game.winner is not None
        if not is_game_over:
            raise ClientError("You can only start a new game once this one is over.")
        room.start_game()
        return

    if room.game is None:
        raise ClientError("Waiting for all players to join.")
    try:
        if kind == "move":
            room.game.move(seat, (int(message["row"]), int(message["col"])))
        elif kind == "wall":
            wall = Wall(int(message["row"]), int(message["col"]), str(message["orientation"]))
            room.game.place_wall(seat, wall)
        else:
            raise ClientError(f"Unknown action {kind!r}.")
    except (KeyError, TypeError, ValueError):
        raise ClientError("Malformed action.")
    except IllegalAction as error:
        raise ClientError(str(error))


async def send_error(connection: ServerConnection, text: str) -> None:
    await connection.send(json.dumps({"type": "error", "message": text}))


async def join(connection: ServerConnection) -> tuple[Room, int] | None:
    """Keep reading until the client has created or joined a room. None if they leave first."""
    async for raw in connection:
        try:
            message = json.loads(raw)
            kind = message.get("type")
            if kind == "create":
                room = create_room(message)
            elif kind == "join":
                code = str(message.get("room") or "").strip().upper()
                if (room := rooms.get(code)) is None:
                    raise ClientError(f"There is no room {code!r}.")
            else:
                raise ClientError("Create or join a room first.")
            seat = take_seat(room, message, connection)
        except (ClientError, json.JSONDecodeError, AttributeError) as error:
            await send_error(connection, str(error) or "Malformed message.")
            continue
        token = room.players[seat].token
        joined = {"type": "joined", "room": room.code, "seat": seat, "token": token}
        joined["join_url"] = join_url(connection.request, room.code)
        await connection.send(json.dumps(joined))
        return room, seat
    return None


async def handle_connection(connection: ServerConnection) -> None:
    try:
        joined = await join(connection)
    except ConnectionClosed:
        return
    if joined is None:
        return
    room, seat = joined

    room.send_state_to_everyone()
    try:
        async for raw in connection:
            try:
                apply_action(room, seat, json.loads(raw))
            except (ClientError, json.JSONDecodeError, AttributeError) as error:
                await send_error(connection, str(error) or "Malformed message.")
                continue
            room.send_state_to_everyone()
    except ConnectionClosed:
        pass
    finally:
        player = room.players[seat]
        is_still_this_connection = player.connection is connection
        if is_still_this_connection:
            player.connection = None
            room.send_state_to_everyone()


def join_url(request: Request, room_code: str) -> str:
    """The link others use to join, swapping localhost for this machine's network address."""
    scheme = request.headers.get("X-Forwarded-Proto", "http")
    host = request.headers["Host"]
    hostname, colon, port = host.rpartition(":")
    has_port = colon and not hostname.endswith(":")  # a bare IPv6 address has colons but no port
    if not has_port:
        hostname, port = host, ""
    if hostname in LOOPBACK_HOSTS:
        hostname = local_network_address()
    address = f"{hostname}:{port}" if port else hostname
    return f"{scheme}://{address}/?room={room_code}"


def qr_code_svg(request: Request) -> bytes | None:
    query = parse_qs(urlsplit(request.path).query)
    room_code = query.get("room", [""])[0].upper()
    if room_code not in rooms:
        return None
    svg = io.BytesIO()
    segno.make(join_url(request, room_code), error="m").save(svg, kind="svg", scale=8, border=2)
    return svg.getvalue()


def serve_page(connection: ServerConnection, request: Request) -> Response | None:
    path = urlsplit(request.path).path
    if path == "/ws":
        return None
    if path == "/":
        body = INDEX_HTML.read_bytes()
        content_type = "text/html; charset=utf-8"
    elif path == "/qr.svg" and (svg := qr_code_svg(request)) is not None:
        body = svg
        content_type = "image/svg+xml"
    else:
        return connection.respond(HTTPStatus.NOT_FOUND, "Not found\n")
    headers = Headers([("Content-Type", content_type), ("Content-Length", str(len(body)))])
    return Response(HTTPStatus.OK, "OK", headers, body)


def local_network_address() -> str:
    """The address other devices on the same network can reach this machine on."""
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("10.255.255.255", 1))  # No packet is sent; this only picks a route.
        return probe.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        probe.close()


async def main() -> None:
    parser = argparse.ArgumentParser(description="Run the Quoridor server.")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    async with serve(handle_connection, args.host, args.port, process_request=serve_page) as server:
        print(f"Quoridor is running. On this computer: http://localhost:{args.port}")
        print(f"Others on the same network:            http://{local_network_address()}:{args.port}")
        await server.serve_forever()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
