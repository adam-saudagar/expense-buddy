import asyncio
import logging

import uvicorn

from src.core import config
from src.bot.main import create_bot
from src.web.deps import repository

logger = logging.getLogger("expense-buddy")


async def run_app() -> None:
    """
    Input: none.
    Output: none; runs the Discord bot and the FastAPI web portal in one asyncio loop
    and shuts the other task down if either stops.
    """
    if not config.DISCORD_BOT_TOKEN or config.DISCORD_BOT_TOKEN == "your_discord_bot_token_here":
        raise RuntimeError("DISCORD_BOT_TOKEN is not set in .env!")

    bot = create_bot(repository)
    server = uvicorn.Server(
        uvicorn.Config(
            "src.web.app:app",
            host=config.WEB_HOST,
            port=config.WEB_PORT,
            log_level="info",
        )
    )
    bot_task = asyncio.create_task(bot.start(config.DISCORD_BOT_TOKEN))
    server_task = asyncio.create_task(server.serve())
    done, pending = await asyncio.wait(
        {bot_task, server_task}, return_when=asyncio.FIRST_COMPLETED
    )

    if server_task not in done:
        server.should_exit = True
    if bot_task not in done and not bot.is_closed():
        await bot.close()
    for task in pending:
        try:
            await asyncio.wait_for(task, timeout=5)
        except Exception:
            task.cancel()
    for task in done:
        exc = task.exception()
        if exc:
            raise exc


def main() -> None:
    """Input: none. Output: none; runs the combined bot + web portal process."""
    logger.info("Starting Expense Buddy combined bot + web portal...")
    try:
        asyncio.run(run_app())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
