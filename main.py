import asyncio
import logging
import os
import sys
from typing import Any, Optional

import httpx
from anthropic import AsyncAnthropic, APIError, RateLimitError

# Profesyonel log yapılandırması
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger("bot-req")


class SmartBotRequester:
    """
    Asenkron HTTP isteklerini yöneten ve gelen verileri
    Claude API ile analiz edip özetleyen modüler bot motoru.
    """

    def __init__(self, anthropic_api_key: str, max_retries: int = 3):
        self.claude = AsyncAnthropic(api_key=anthropic_api_key)
        self.max_retries = max_retries
        self.headers = {
            "User-Agent": "BotReq-OpenSource/2.0",
            "Accept": "application/json",
        }

    async def fetch_with_retry(self, url: str) -> Optional[dict[str, Any]]:
        """Exponential backoff (artan bekleme süresi) ile güvenli HTTP GET isteği atar."""
        async with httpx.AsyncClient(headers=self.headers, timeout=15.0) as client:
            for attempt in range(1, self.max_retries + 1):
                try:
                    logger.info(f"[{attempt}/{self.max_retries}] Veri çekiliyor: {url}")
                    response = await client.get(url)
                    response.raise_for_status()
                    return response.json()
                except httpx.HTTPError as e:
                    logger.warning(f"İstek hatası ({attempt}. deneme): {e}")
                    if attempt < self.max_retries:
                        wait_time = 2**attempt  # 2sn, 4sn, 8sn...
                        await asyncio.sleep(wait_time)
                    else:
                        logger.error(f"Maksimum deneme sayısına ulaşıldı: {url}")
        return None

    async def analyze_with_claude(self, raw_data: dict[str, Any], task: str) -> str:
        """Çekilen ham JSON verisini Claude'a göndererek yapılandırılmış yanıt alır."""
        try:
            logger.info("Veri analiz için Claude'a gönderiliyor...")
            message = await self.claude.messages.create(
                model="claude-sonnet-4-6",
                max_tokens=1024,
                system=(
                    "Sen açık kaynak bot geliştiricilerine yardımcı olan teknik bir asistansın. "
                    "Sana verilen ham API verilerini net, kısa ve eyleme geçirilebilir şekilde analiz et."
                ),
                messages=[
                    {
                        "role": "user",
                        "content": f"Görev: {task}\n\nHam Veri:\n{raw_data}",
                    }
                ],
            )
            return message.content[0].text
        except RateLimitError:
            logger.error("Claude API hız sınırına (Rate Limit) takıldınız.")
            return "Hata: API hız sınırı aşıldı, lütfen daha sonra tekrar deneyin."
        except APIError as e:
            logger.error(f"Claude API hatası: {e}")
            return f"API Hatası oluştu: {e}"


async def main() -> None:
    api_key = os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        logger.critical("ANTHROPIC_API_KEY ortam değişkeni bulunamadı!")
        sys.exit(1)

    bot = SmartBotRequester(anthropic_api_key=api_key)

    # Örnek senaryo: GitHub API üzerinden açık kaynak bir reponun son durumunu çekip Claude'a yorumlatma
    target_url = "https://api.github.com/repos/anthropics/anthropic-sdk-python"
    repo_data = await bot.fetch_with_retry(target_url)

    if repo_data:
        # Gereksiz büyük alanları filtreleyip sadece önemli metrikleri alalım
        filtered_data = {
            "name": repo_data.get("full_name"),
            "stars": repo_data.get("stargazers_count"),
            "open_issues": repo_data.get("open_issues_count"),
            "description": repo_data.get("description"),
            "updated_at": repo_data.get("updated_at"),
        }

        summary = await bot.analyze_with_claude(
            raw_data=filtered_data,
            task="Bu açık kaynak projesinin topluluk aktivitesini ve güncel durumunu 3 maddede özetle.",
        )
        print("\n--- CLAUDE ANALİZ RAPORU ---\n")
        print(summary)


if __name__ == "__main__":
    asyncio.run(main())
