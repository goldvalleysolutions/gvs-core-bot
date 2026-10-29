# [Job] Bot

One line: what this bot does for the person who runs it.

_Screenshot of the chat or setup screen._

## Up and running in 5 minutes

```bash
docker run -d -p 8080:8080 -v <slug>-bot-data:/data goldvalleysolutions/<slug>-bot
```

Open http://localhost:8080 and finish `/setup`.

## What it can do

- …

## Prerequisites

The stub model needs nothing. Live providers need a key entered on `/setup`.

## Estimated monthly cost

Formula + table by how often it runs and how chatty it is. Default spend cap **$25**.

## Admin

Bot admin (password, created on `/setup`) vs GVS operator (signed token).

## Configuration

Manifest, `/data`, port 8080, spend cap.

## Updates and backups

Pull a new image. Back up `/data/bot.db` and `/data/bot.key` separately.

## FAQ

**Working with health records?** When you run a project yourself, you choose an AI provider and host that fit your compliance needs. Our hosting and builds don't process patient health information.

## Help and paid services

Gold Valley Solutions offers paid **setup, configuration, training and hosting**.
See the [Gold Valley Bots pricing page](https://www.goldvalleysolutions.com/).

## License

Apache License 2.0.
