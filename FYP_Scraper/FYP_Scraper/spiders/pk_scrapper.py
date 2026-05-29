# weather_scrapper/spiders/pk_scrapper.py
import scrapy
import json
import os
from datetime import datetime


class PkScrapperSpider(scrapy.Spider):
    name = "pk_scrapper"
    allowed_domains = ["timeanddate.com"]

    custom_settings = {
        "ROBOTSTXT_OBEY": False,
        "DOWNLOAD_DELAY": 1.5,
        "CONCURRENT_REQUESTS": 6,
        "USER_AGENT": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "FEED_EXPORT_ENCODING": "utf-8",
    }

    CITIES = {
        "Lahore": ("lahore", None),
        "Faisalabad": ("faisalabad", None),
        "Karachi": ("karachi", None),
        "Kasur": ("kasur", "1388646"),
        "Sargodha": ("sargodha", None),
        "Sheikhupura": ("sheikhupura", "1165980"),
        "Gujranwala": ("gujranwala", None),
        "Rawalpindi": ("rawalpindi", None),
        "Sahiwal": ("sahiwal", None),
        "Islamabad": ("islamabad", None),
    }

    def start_requests(self):
        path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "unique_dates.json")
        with open(path) as f:
            dates = json.load(f)

        for date_str in dates:
            try:
                dt = datetime.strptime(date_str, "%Y-%m-%d")
            except ValueError:
                continue

            for city_name, (slug, num_id) in self.CITIES.items():
                base = f"https://www.timeanddate.com/weather/@{num_id}/historic" if num_id else f"https://www.timeanddate.com/weather/pakistan/{slug}/historic"
                url = f"{base}?month={dt.month}&year={dt.year}"

                yield scrapy.Request(
                    url=url,
                    callback=self.parse_monthly,
                    meta={"city": city_name, "date": date_str, "day": dt.day},
                    dont_filter=True
                )

    def parse_monthly(self, response):
        city = response.meta["city"]
        date_str = response.meta["date"]
        day = response.meta["day"]

        # Try monthly table first (always works for old dates)
        for row in response.css("table.zebra tr"):
            th = row.css("th::text").get()
            if th and th.strip().lstrip("0") == str(day).lstrip("0"):
                yield {
                    "date": date_str,
                    "city": city,
                    "source": "monthly_table",
                    "source_url": response.url,
                    "temperature_high_low": row.css("td:nth-child(2)::text").get(default="").strip(),
                    "weather_condition": row.css("td:nth-child(4)::text").get(default="").strip(),
                    "precipitation": row.css("td:nth-child(5)::text").get(default="").strip(),
                    "wind": row.css("td:nth-child(6)::text").get(default="").strip(),
                    "humidity": row.css("td:nth-child(7)::text").get(default="").strip(),
                }
                return  # Best data found — stop here

        # Fallback to detailed page
        detail_url = response.url + f"&hd={date_str}"
        yield scrapy.Request(detail_url, callback=self.parse_detailed, meta=response.meta, dont_filter=True)

    def parse_detailed(self, response):
        city = response.meta["city"]
        date_str = response.meta["date"]

        if "No weather data available" in response.text:
            self.logger.info(f"No detailed data for {city} on {date_str}")
            return

        item = {
            "date": date_str,
            "city": city,
            "source": "detailed_page",
            "source_url": response.url,
        }

        # 1. Main Temperature
        item["temperature"] = response.css("div.h2::text").get(default="").strip()

        # 2. Feels Like
        item["feels_like"] = response.css("div.h2 + div::text, div.h2 ~ div::text").get(default="").strip()

        # 3. Weather Condition / Description
        cond = response.css("div#qfacts p::text, p::text").getall()
        item["weather_condition"] = " | ".join([c.strip() for c in cond if c.strip()])

        # 4. All key-value info (Wind, Humidity, Pressure, etc.)
        for tr in response.css("table.bk-focus__info tr, .bk-focus__info tr"):
            key = tr.css("th::text").get(default="").strip().rstrip(":")
            val = tr.css("td::text").get(default="").strip()
            if key and val:
                key = key.lower().replace(" ", "_").replace("-", "_")
                item[key] = val

        # 5. Sunrise, Sunset, Moonrise, Moonset, Day Length
        for tr in response.css("table#wt-sm tr, table.wt-sm tr"):
            cells = tr.css("th::text, td::text").getall()
            cells = [c.strip() for c in cells if c.strip()]
            if len(cells) >= 2:
                key = cells[0].lower().replace(" ", "_").replace(":", "")
                item[key] = cells[1]

        # 6. UV Index, Comfort Level, etc.
        for block in response.css("div.bk-focus__ql-item, .bk-focus__ql-item"):
            label = block.css("div::text, span::text").get(default="").strip().rstrip(":")
            value = block.css("span::text, div::text").getall()
            value = " ".join([v.strip() for v in value if v.strip()])
            if label and value:
                key = label.lower().replace(" ", "_").replace("-", "_")
                item[key] = value

        # 7. Extra description
        extra = response.css("div#read-more-content p::text, .read-more-content p::text").getall()
        if extra:
            item["detailed_description"] = " | ".join([t.strip() for t in extra if t.strip()])

        yield item