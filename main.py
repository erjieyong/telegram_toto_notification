import re
import asyncio
import json
import os

from selenium import webdriver
from tempfile import mkdtemp
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from telegram import Bot

# The span holding the jackpot amount, e.g. "$10,000,000"
JACKPOT_XPATH = "//*[@id='draw_info_lottery_jackpot_lbl']//span[contains(text(), '$')]"


def get_toto_jackpot():
    options = webdriver.ChromeOptions()
    service = webdriver.ChromeService("/opt/chromedriver")

    options.binary_location = "/opt/chrome/chrome"
    options.add_argument("--headless=new")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-gpu")
    options.add_argument("--window-size=1280x1696")
    options.add_argument("--single-process")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--disable-dev-tools")
    options.add_argument("--no-zygote")
    # options.add_argument(f"--user-data-dir={mkdtemp()}")
    # options.add_argument(f"--data-path={mkdtemp()}")
    # options.add_argument(f"--disk-cache-dir={mkdtemp()}")
    # options.add_argument("--remote-debugging-port=9222")

    chrome = webdriver.Chrome(options=options, service=service)

    try:
        chrome.get("https://online.singaporepools.com/lottery/toto")

        # Wait for the jackpot amount span (e.g. "$10,000,000") to render
        jackpot_span = WebDriverWait(chrome, 60).until(
            EC.visibility_of_element_located((By.XPATH, JACKPOT_XPATH))
        )
        jackpot_amount = jackpot_span.text

        numbers = re.findall(r"\d+", jackpot_amount)
        result = "".join(numbers)  # Join the extracted numbers
        return int(result)
    except Exception as e:
        print(f"Error scraping jackpot: {e!r}")
        try:
            print(f"Page title: {chrome.title}")
            print(f"Page source (first 3000 chars):\n{chrome.page_source[:3000]}")
        except Exception as dump_error:
            print(f"Could not dump page: {dump_error}")
        raise
    finally:
        chrome.quit()


async def send_notification(message, prize=None):
    """
    Sends a message via Telegram to all configured chat IDs.
    If prize is given, the message is only sent when prize >= PRIZE_THRESHOLD.
    Supports multiple chat IDs separated by commas in the CHAT_ID environment variable.
    """
    try:
        if prize is not None and prize < int(os.environ["PRIZE_THRESHOLD"]):
            print(f"Prize SGD {prize:,} below threshold, skipping notification")
            return

        bot = Bot(token=os.environ["BOT_TOKEN"])

        # Parse chat IDs from environment variable (supports comma-separated list)
        chat_ids_str = os.environ["CHAT_ID"]
        chat_ids = [chat_id.strip() for chat_id in chat_ids_str.split(",")]

        # Track success and failures
        successful_sends = []
        failed_sends = []

        # Send to each chat ID independently
        for chat_id in chat_ids:
            try:
                await bot.send_message(chat_id=chat_id, text=message)
                successful_sends.append(chat_id)
                print(f"Message sent successfully to chat ID: {chat_id}")
            except Exception as chat_error:
                failed_sends.append(chat_id)
                print(f"Error sending message to chat ID {chat_id}: {chat_error}")

        # Summary logging
        if successful_sends:
            print(
                f"Successfully sent to {len(successful_sends)} chat(s): {', '.join(successful_sends)}"
            )
        if failed_sends:
            print(
                f"Failed to send to {len(failed_sends)} chat(s): {', '.join(failed_sends)}"
            )

    except Exception as e:
        print(f"Error sending message: {e}")


async def get_chat_id():
    from dotenv import load_dotenv

    load_dotenv()

    bot = Bot(token=os.environ["BOT_TOKEN"])
    updates = await bot.get_updates()

    for update in updates:
        if update.message:
            print(update.message.chat.id, update.message.chat.title)


def handler(event=None, context=None):
    """
    AWS Lambda entry point.
    """
    try:
        # Get the prize amount
        prize = get_toto_jackpot()
        print(f"Jackpot prize found: SGD {prize:,}")

        # Run the notification in an async loop
        message = f"The upcoming TOTO prize is SGD {prize:,}! Don't miss out!"
        asyncio.run(send_notification(message, prize=prize))

        return {
            "statusCode": 200,
            "body": json.dumps({"message": "Notification processed successfully"}),
        }
    except Exception as e:
        print(f"Error in Lambda function: {e}")

        # Alert all chats so failures don't go unnoticed (no prize => no threshold check)
        try:
            alert = f"⚠️ TOTO notifier failed: {type(e).__name__}: {str(e)[:500]}"
            asyncio.run(send_notification(alert))
        except Exception as alert_error:
            print(f"Error sending failure alert: {alert_error}")

        return {"statusCode": 500, "body": json.dumps({"error": str(e)})}


if __name__ == "__main__":
    asyncio.run(get_chat_id())
