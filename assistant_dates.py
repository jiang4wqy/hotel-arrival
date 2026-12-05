"""Resolve conversational dates against the calendar and the selected booking dates."""
import calendar
import re
from datetime import datetime, timedelta, timezone

from assistant_tools import ScopeError, iso


MONTH = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
RELATIVE = {"今天": 0, "今日": 0, "明天": 1, "明日": 1, "昨天": -1, "昨日": -1, "后天": 2, "前天": -2,
            "today": 0, "tomorrow": 1, "yesterday": -1}
DATE = re.compile(
    r"(?<!\d)(?P<year>\d{4})\s*[-/年]\s*(?P<month>\d{1,2})(?:\s*[-/月]\s*(?P<day>\d{1,2})(?:日|号)?|月?)(?![\d/-])"
    rf"|\b(?P<en_month>{MONTH})\s+(?P<en_day>\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(?P<en_year>\d{{4}}))?\b"
    rf"|\b(?P<day_first>\d{{1,2}})(?:st|nd|rd|th)?\s+(?P<month_second>{MONTH})(?:,?\s+(?P<year_last>\d{{4}}))?\b"
    rf"|\b(?P<month_only>{MONTH})\s+(?P<month_year>\d{{4}})\b"
    r"|(?<![\d./-])(?P<short_month>\d{1,2})\s*(?:月|[./-])\s*(?P<short_day>\d{1,2})(?:日|号)?(?![\d./-])"
    r"|(?<!\d)(?P<bare_day>\d{1,2})[号日]"
    r"|(?P<relative>今天|今日|明天|明日|昨天|昨日|后天|前天|\btoday\b|\btomorrow\b|\byesterday\b)", re.I)


def topic_without_dates(text):
    text = DATE.sub(" ", text)
    text = re.sub(r"(?:最近(?:的)?|过去)(?:一|1)?个?月|上个?月|本月|上周|本周|去年|"
                  r"\b(?:latest|last|past|trailing|this)\s+(?:month|week|quarter|year)\b", " ", text, flags=re.I)
    return text.strip(" \t，,。.？?：:（）()")


def is_date_reply(text):
    if not DATE.search(text):
        return False
    rest = re.sub(r"[\s，,。.?？!！]", "", DATE.sub("", text)).lower()
    return bool(re.fullmatch(r"(?:那|那么|就|换成|改成|改为|查一下|看看|看|查|请|帮我|的话|的|呢|吧|和|至|到|"
                             r"howabout|whatabout|on|for|please|instead|and|to|from)*", rest))


def today():
    return datetime.now(timezone(timedelta(hours=8), "Asia/Shanghai")).date()


def resolve_dates(text, observed):
    """Return each requested date in order. A yearless day needs an unambiguous year."""
    dates, relative = [], []
    for match in DATE.finditer(text):
        if match["relative"]:
            day = (today() + timedelta(days=RELATIVE[match["relative"].lower()])).isoformat()
            dates.append(day)
            relative.append(day)
            continue
        if match["bare_day"]:
            number = int(match["bare_day"])
            if not 1 <= number <= 31:
                raise ScopeError("date")
            matching = [day for day in observed if day.endswith(f"-{number:02d}")]
            if len(matching) != 1:
                raise ScopeError("date")
            dates.extend(matching)
            continue
        year = match["year"] or match["en_year"] or match["year_last"] or match["month_year"]
        month_name = match["en_month"] or match["month_second"] or match["month_only"]
        month = datetime.strptime(month_name[:3], "%b").month if month_name else int(match["month"] or match["short_month"])
        day = match["day"] or match["en_day"] or match["day_first"] or match["short_day"]
        if not year:
            suffix = f"-{month:02d}-{int(day):02d}"
            iso("2000" + suffix)
            years = {d[:4] for d in observed if d.endswith(suffix)} or {d[:4] for d in observed}
            if len(years) != 1:
                raise ScopeError("year")
            year = years.pop()
        first = iso(f"{year}-{month:02d}-{int(day or 1):02d}")
        dates.append(first)
        if not day:
            dates.append(f"{year}-{month:02d}-{calendar.monthrange(int(year), month)[1]:02d}")
    if len(dates) > 2 or dates != sorted(dates):
        raise ScopeError("date")
    return dates, relative
