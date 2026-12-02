# Quoridor

Quoridor in the browser for 2, 3 or 4 players, played over websockets.
One person runs the server on their laptop; everyone else joins from a browser
with a room code or a shareable link. No accounts.

![A 4-player game: four pawns race to their own side while placing walls in their colour, ending in a win](docs/gameplay.gif)

Rules follow the [official rulebook](https://www.themindcafe.sg/wp-content/uploads/2018/04/Quoridor.pdf):
10 walls each with 2 players, 7 each with 3 players, 5 each with 4 players, pawns can jump each other
(diagonally when a wall or pawn is behind), and a wall may never cut off a player's last path to their goal.
The rulebook has no 3-player game, so that one is a house rule: the 4-player rules with
the right-hand seat left empty.

## Run it

Needs Python 3.11 or newer.

Short using uv:

```shell
uv sync
uv run python server.py
```

Or the long way without uv:

```shell
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python server.py
```

The server prints two addresses:

```
Quoridor is running. On this computer: http://localhost:8000
Others on the same network:            http://192.168.1.23:8000
```

Share the second one, or press **Show QR code** in a game for phones to scan; the QR code and the share
link always use the network address, even when you opened the game on `localhost`. Use `--port 9000` for another port.

## Playing at the camp (no router access needed)

The server listens on `0.0.0.0`, so any device on the same wifi can reach your laptop
at the printed address. You don't have to change anything on the router.

If others can't open the page:

1. **Firewall.** Allow Python through your laptop's firewall when your OS asks.
   On Linux with ufw: `sudo ufw allow 8000/tcp`.
2. **Guest wifi that isolates devices.** Many event networks block devices from
   talking to each other. Then either:
   - turn on a **phone hotspot** and have everyone join it, or
   - open a free tunnel so the game gets a public link that works on any network:
     `cloudflared tunnel --url http://localhost:8000`
     ([install cloudflared](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/)).
     Share the `https://….trycloudflare.com` link it prints; websockets work through it.

## How to play

- Pick a name and a colour, or paste an image link to use a picture as your pawn
  (it falls back to your colour if the image doesn't load).
- Create a 2-, 3- or 4-player game and share the link (it contains the room code), show its QR code
  for phones to scan, or type a code to join.
  The game starts when every seat is filled.
- Press Rules (top right) to read the rules in a see-through popup over the board.
- Click a highlighted square to move. Hover over a gap between squares and click to place a wall.
  On a phone, tap a gap once to preview the wall and again to place it.
- Your own pawn always starts at the bottom of your screen. The coloured board edges show each player's goal.
- Refreshing or losing connection is fine: you get your seat back automatically.
- **Leave room** really gives up your seat, so someone else can take it. If a game was running,
  it stops and a fresh game starts once every seat is filled again.
- When someone wins, anyone can press **Play again**; the starting player rotates.
- Whoever creates the room is the **host**. The host can remove players, restart the game at any time,
  and end the room, which sends everyone back to the main page. If the host leaves, the next player
  (preferring one who is online) becomes host. The room disappears once the last player leaves.

Rooms live in memory, so restarting the server ends all games.

## Development

```sh
pip install -r requirements.txt pytest
python -m pytest
```

- `game.py` holds the rules and knows nothing about networking.
- `server.py` serves the page, manages rooms and relays moves. The server checks every move,
  and sends each player the moves and walls that are legal for them.
- `static/index.html` is the whole client.
