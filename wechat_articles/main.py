"""交互式 CLI 入口"""

import asyncio
import sys
from datetime import datetime, timedelta
from pathlib import Path

import click
import questionary
import requests

from wechat_articles.auth import save_cookies, setup_instructions, is_authenticated, load_cookies
from wechat_articles.config import TopicConfig
from wechat_articles.extractor import extract_article, save_article
from wechat_articles.filter import ArticleFilter
from wechat_articles.weread_api import WeReadAPI

DEFAULT_OUTPUT = Path.cwd() / "output"

# 预置的订阅公众号列表（从微信读书书架获取）
MP_ACCOUNTS = {
    "知产库": "MP_WXS_3004172094",
    "知产力": "MP_WXS_2397598137",
    "知识产权那点事": "MP_WXS_3075247617",
    "知产前沿": "MP_WXS_3570797441",
    "知产宝": "MP_WXS_3080612734",
    "知产北京": "MP_WXS_3279072473",
    "IPRdaily": "MP_WXS_3084032728",
    "中华商标杂志": "MP_WXS_3079719722",
    "金杜研究": "MP_WXS_3084336325",
    "版话": "MP_WXS_2392609854",
    "IP控控": "MP_WXS_2398288863",
    "广州知识产权法院": "MP_WXS_3229772692",
    "上海高院": "MP_WXS_3072714399",
    "江苏高院": "MP_WXS_3096726800",
    "最高人民法院知识产权法庭": "MP_WXS_3536990739",
    "兰台律师事务所": "MP_WXS_3890830274",
    "兰台劳动": "MP_WXS_3081097117",
    "公司法权威解读": "MP_WXS_3298134095",
    "新技术与法律": "MP_WXS_3241801453",
}


@click.group(invoke_without_command=True)
@click.pass_context
def cli(ctx):
    """批量提取微信公众号文章并保存为 Markdown"""
    if ctx.invoked_subcommand is None:
        interactive_mode()


@cli.command()
def setup():
    """配置微信读书登录（仅需一次）"""
    print(setup_instructions())

    if is_authenticated():
        print("✅ 已检测到已保存的 Cookie，如需重新设置请继续。\n")

    if not questionary.confirm("准备好粘贴 Cookie 了吗？").ask():
        print("已取消，可随时重新运行: wechat-articles setup")
        return

    cookie_text = questionary.text(
        "粘贴 document.cookie 的输出结果:",
    ).ask()

    if cookie_text:
        save_cookies(cookie_text)
        print("\n✅ Cookie 已保存到 ~/.wechat-articles/auth.json")
        print("   现在可以运行: wechat-articles fetch --account 知产库")
    else:
        print("❌ 未输入任何内容，设置取消。")


@cli.command()
@click.option("--account", "-a", help="公众号名称（多个用逗号分隔）")
@click.option("--days", "-d", type=int, help="最近 N 天")
@click.option("--topic", "-t", help="主题（多个用逗号分隔，或 all）")
@click.option("--urls", "-u", type=click.Path(exists=True), help="从 URL 列表文件提取")
@click.option("--output", "-o", type=click.Path(), default=str(DEFAULT_OUTPUT), help="输出目录")
@click.option("--pages", "-p", type=int, default=5, help="翻页数量（每页20篇）")
@click.option("--list-accounts", "-l", is_flag=True, help="列出所有可用公众号")
def fetch(account, days, topic, urls, output, pages, list_accounts):
    """从微信读书提取公众号文章"""
    output_dir = Path(output)
    output_dir.mkdir(parents=True, exist_ok=True)
    config = TopicConfig()
    articles_to_extract = []

    # 列出可用公众号
    if list_accounts:
        print("📋 你的微信读书订阅的公众号：")
        for name, bid in MP_ACCOUNTS.items():
            print(f"  {name}  ({bid})")
        print(f"\n共 {len(MP_ACCOUNTS)} 个")
        return

    # 从 URL 文件提取
    if urls:
        url_list = Path(urls).read_text(encoding="utf-8").strip().splitlines()
        url_list = [u.strip() for u in url_list if u.strip()]
        for url in url_list:
            from wechat_articles.filter import ArticleInfo
            articles_to_extract.append(ArticleInfo(title="", url=url))

    # 从微信读书获取文章列表
    if account:
        if not is_authenticated():
            print("❌ 未配置微信读书 Cookie，请先运行: wechat-articles setup")
            sys.exit(1)

        try:
            api = WeReadAPI()
        except ValueError as e:
            print(f"❌ {e}")
            sys.exit(1)

        accounts = [a.strip() for a in account.split(",")]
        for acc in accounts:
            book_id = MP_ACCOUNTS.get(acc)
            if not book_id:
                print(f"⚠️  未知公众号: {acc}，可用: {', '.join(MP_ACCOUNTS.keys())}")
                continue

            print(f"🔍 获取 {acc} 的文章列表...")
            mp_articles = api.get_all_articles(book_id, max_pages=pages)
            print(f"   找到 {len(mp_articles)} 篇")
            for a in mp_articles:
                articles_to_extract.append(a.to_article_info())

    # 去重
    seen = set()
    unique_articles = []
    for art in articles_to_extract:
        if art.url not in seen:
            seen.add(art.url)
            unique_articles.append(art)
    articles_to_extract = unique_articles

    # 时间筛选
    art_filter = ArticleFilter(days=days)
    articles_to_extract = art_filter.filter(articles_to_extract, [])
    print(f"📅 时间筛选后: {len(articles_to_extract)} 篇")

    # 主题筛选
    selected_topics = []
    if topic:
        if topic.lower() == "all":
            selected_topics = config.topic_names
        else:
            selected_topics = [t.strip() for t in topic.split(",")]

    articles_with_topics = []
    for art in articles_to_extract:
        text = f"{art.title} {art.summary}"
        matched_topics = config.classify(text)
        if selected_topics:
            matched_topics = [t for t in matched_topics if t in selected_topics]
            if not matched_topics:
                continue
        articles_with_topics.append((art, matched_topics))

    print(f"🏷️  主题筛选后: {len(articles_with_topics)} 篇")

    if not articles_with_topics:
        print("没有符合筛选条件的文章")
        return

    # 提取正文
    asyncio.run(_extract_all(articles_with_topics, output_dir))


async def _extract_all(articles_with_topics, output_dir):
    """批量提取文章正文"""
    total = len(articles_with_topics)
    for i, (art, topics) in enumerate(articles_with_topics, 1):
        print(f"\n[{i}/{total}] {art.title or art.url}")
        try:
            if not art.url.startswith("https://mp.weixin.qq.com/"):
                print(f"   [!] 无效的文章链接: {art.url}")
                continue

            pub_time_str = None
            if art.publish_time:
                pub_time_str = art.publish_time.strftime("%Y-%m-%d %H:%M:%S")

            # 按公众号建子目录放图片
            article_output_dir = output_dir / (art.account or "unknown")

            extracted = await extract_article(art.url, topics, publish_time=pub_time_str, base_output_dir=article_output_dir)
            if not extracted:
                continue

            if art.account and not extracted.account:
                extracted.account = art.account

            save_article(extracted, output_dir)

            for topic in topics:
                topic_dir = output_dir / "主题" / topic
                save_article(extracted, topic_dir)

        except Exception as e:
            print(f"   [!] 提取失败: {e}")
            continue

    print(f"\n✅ 完成！输出目录: {output_dir}")


def interactive_mode():
    """交互式模式"""
    print("=" * 50)
    print("  微信公众号文章批量提取工具")
    print("=" * 50)

    # 检查是否已设置
    if not is_authenticated():
        print("\n⚠️  首次使用需要配置微信读书 Cookie")
        if questionary.confirm("现在配置？").ask():
            print(setup_instructions())
            cookie_text = questionary.text(
                "粘贴 document.cookie 的输出结果:",
            ).ask()
            if cookie_text:
                save_cookies(cookie_text)
                print("✅ 配置完成！\n")
            else:
                print("已跳过，可稍后运行: wechat-articles setup\n")

    # 选择模式
    mode = questionary.select(
        "选择提取模式:",
        choices=[
            questionary.Choice("📱 从微信读书提取（已订阅的公众号）", value="weread"),
            questionary.Choice("🔗 从 URL 列表文件提取", value="urls"),
        ],
    ).ask()

    if not mode:
        sys.exit(0)

    articles_to_extract = []

    if mode == "weread":
        if not is_authenticated():
            print("❌ 未配置 Cookie")
            return

        # 列出可用公众号让用户选
        account_names = list(MP_ACCOUNTS.keys())
        selected_accounts = questionary.checkbox(
            "选择公众号（空格勾选，回车确认）:",
            choices=[questionary.Choice(name, value=name) for name in account_names],
        ).ask()

        if not selected_accounts:
            return

        try:
            api = WeReadAPI()
        except ValueError as e:
            print(f"❌ {e}")
            return

        pages = questionary.select(
            "每号文章数(max):",
            choices=[
                questionary.Choice("最近 20 篇", value=1),
                questionary.Choice("最近 60 篇", value=3),
                questionary.Choice("最近 100 篇", value=5),
                questionary.Choice("最近 200 篇", value=10),
            ],
            default=3,
        ).ask()

        for acc in selected_accounts:
            book_id = MP_ACCOUNTS[acc]
            print(f"\n🔍 获取 {acc}...")
            mp_articles = api.get_all_articles(book_id, max_pages=pages)
            print(f"   找到 {len(mp_articles)} 篇")
            for a in mp_articles:
                articles_to_extract.append(a.to_article_info())

    elif mode == "urls":
        url_file = questionary.path(
            "选择 URL 列表文件:",
            only_directories=False,
        ).ask()
        if not url_file:
            return
        url_list = Path(url_file).read_text(encoding="utf-8").strip().splitlines()
        url_list = [u.strip() for u in url_list if u.strip()]
        for url in url_list:
            from wechat_articles.filter import ArticleInfo
            articles_to_extract.append(ArticleInfo(title="", url=url))
        print(f"📄 从文件读取 {len(articles_to_extract)} 个 URL")

    if not articles_to_extract:
        print("❌ 没有找到文章")
        return

    # 去重
    seen = set()
    unique = []
    for art in articles_to_extract:
        if art.url not in seen:
            seen.add(art.url)
            unique.append(art)
    articles_to_extract = unique
    print(f"\n📊 去重后共 {len(articles_to_extract)} 篇文章")

    # 时间范围
    time_choice = questionary.select(
        "选择时间范围:",
        choices=[
            questionary.Choice("最近 7 天", value=7),
            questionary.Choice("最近 30 天", value=30),
            questionary.Choice("最近 3 个月", value=90),
            questionary.Choice("全部", value=None),
        ],
        default=30,
    ).ask()

    # 主题
    config = TopicConfig()
    topic_choices = [questionary.Choice("全部主题", value="all")]
    topic_choices.extend([questionary.Choice(t, value=t) for t in config.topic_names])

    selected_topics = questionary.checkbox(
        "选择要提取的主题（可多选）:",
        choices=topic_choices,
    ).ask()

    if not selected_topics:
        return

    if "all" in selected_topics:
        selected_topics = config.topic_names

    # 筛选
    art_filter = ArticleFilter(days=time_choice)
    articles_to_extract = art_filter.filter(articles_to_extract, [])
    print(f"📅 时间筛选后: {len(articles_to_extract)} 篇")

    articles_with_topics = []
    for art in articles_to_extract:
        text = f"{art.title} {art.summary}"
        matched = config.classify(text)
        matched = [t for t in matched if t in selected_topics]
        if not matched:
            continue
        articles_with_topics.append((art, matched))

    print(f"🏷️  主题筛选后: {len(articles_with_topics)} 篇")

    if not articles_with_topics:
        print("❌ 没有符合筛选条件的文章")
        return

    if not questionary.confirm(
        f"确定提取 {len(articles_with_topics)} 篇文章？", default=True
    ).ask():
        return

    output_dir = Path(
        questionary.text("输出目录:", default=str(DEFAULT_OUTPUT)).ask()
        or str(DEFAULT_OUTPUT)
    )
    output_dir.mkdir(parents=True, exist_ok=True)

    asyncio.run(_extract_all(articles_with_topics, output_dir))


if __name__ == "__main__":
    cli()
