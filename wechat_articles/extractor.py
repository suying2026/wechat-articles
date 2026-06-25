"""文章正文提取：优先简单 HTTP，失败再用 Camoufox + BeautifulSoup + markdownify"""

import asyncio
import html as html_module
import re
import urllib.parse
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import markdownify
import subprocess as subprocess_module
from bs4 import BeautifulSoup


try:
    from camoufox.async_api import AsyncCamoufox
    HAS_CAMOUFOX = True
except ImportError:
    HAS_CAMOUFOX = False


def _camoufox_ready() -> bool:
    """检查 Camoufox 浏览器二进制是否已下载"""
    if not HAS_CAMOUFOX:
        return False
    try:
        from pathlib import Path
        cache_dir = Path.home() / "Library" / "Caches" / "camoufox"
        if cache_dir.exists() and any(cache_dir.iterdir()):
            return True
        return False
    except Exception:
        return False


@dataclass
class ExtractedArticle:
    """提取后的文章"""
    title: str
    author: str
    account: str
    publish_time: str
    source_url: str
    markdown: str
    topics: list[str]


def _extract_publish_time(html_text: str) -> str:
    """从页面 HTML 中提取发布时间"""
    # 尝试从 script 中的 JsDecode
    m = re.search(r"create_time\s*:\s*JsDecode\('([^']+)'\)", html_text)
    if m:
        val = m.group(1)
        try:
            ts = int(val)
            if ts > 0:
                tz = timezone(timedelta(hours=8))
                dt = datetime.fromtimestamp(ts, tz=tz)
                return dt.strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            return val

    # 纯数字时间戳
    m = re.search(r"create_time\s*:\s*(\d+)", html_text)
    if m:
        tz = timezone(timedelta(hours=8))
        dt = datetime.fromtimestamp(int(m.group(1)), tz=tz)
        return dt.strftime("%Y-%m-%d %H:%M:%S")

    # 带引号的时间戳
    m = re.search(r'create_time\s*[:=]\s*["\']?(\d+)["\']?', html_text)
    if m:
        tz = timezone(timedelta(hours=8))
        dt = datetime.fromtimestamp(int(m.group(1)), tz=tz)
        return dt.strftime("%Y-%m-%d %H:%M:%S")

    # 从 meta 或页面文本中尝试
    m = re.search(r'(\d{4}-\d{2}-\d{2})', html_text)
    if m:
        return m.group(1)

    return ""


def _normalize_wechat_url(raw: str) -> str:
    """规范化微信文章 URL"""
    s = str(raw or "").strip()
    if not s:
        return s

    # 去除包裹引号
    if (s.startswith('"') and s.endswith('"')) or (s.startswith("'") and s.endswith("'")):
        s = s[1:-1].strip()
    if s.startswith("<") and s.endswith(">"):
        s = s[1:-1].strip()

    # 去除反斜杠转义
    s = re.sub(r"\\+([:/&?=#%])", r"\1", s)

    # 解码 HTML 实体
    s = html_module.unescape(s)

    # 补齐协议
    if s.startswith("mp.weixin.qq.com/") or s.startswith("//mp.weixin.qq.com/"):
        s = "https://" + s.lstrip("/")

    # 强制 https
    parsed = urllib.parse.urlparse(s)
    if parsed.scheme in ("http", "https") and (parsed.hostname or "").lower() == "mp.weixin.qq.com":
        s = urllib.parse.urlunparse(("https", "mp.weixin.qq.com", parsed.path, parsed.params, parsed.query, parsed.fragment))

    return s


def _download_images(soup: BeautifulSoup, image_dir: Path) -> int:
    """下载文章中的所有图片到本地，更新 soup 中 img src 为本地路径。

    Returns:
        成功下载的图片数量
    """
    image_dir.mkdir(parents=True, exist_ok=True)
    downloaded = 0

    for i, img in enumerate(soup.select("#js_content img")):
        src = img.get("data-src") or img.get("src")
        if not src:
            continue
        # 只处理微信公众号 CDN 图片
        if not ("mmbiz.qpic.cn" in src or "mmbiz.qlogo.cn" in src):
            img["src"] = src
            continue

        # 从 URL 推断扩展名
        ext = ".jpg"
        if "wx_fmt=png" in src:
            ext = ".png"
        elif "wx_fmt=gif" in src:
            ext = ".gif"
        elif "wx_fmt=jpeg" in src:
            ext = ".jpg"

        filename = f"img_{i+1:03d}{ext}"
        filepath = image_dir / filename

        try:
            cmd = [
                "curl", "-4", "-s", "--max-time", "30",
                "--connect-timeout", "10", "-L",
                "-H", "Referer: https://mp.weixin.qq.com/",
                "-o", str(filepath),
                src,
            ]
            result = subprocess_module.run(cmd, capture_output=True, text=True, timeout=40)
            if result.returncode == 0 and filepath.exists() and filepath.stat().st_size > 500:
                img["src"] = f"images/{filename}"
                if "data-src" in img.attrs:
                    del img["data-src"]
                downloaded += 1
                continue
        except Exception:
            pass

        # 下载失败，保留原始 data-src 作为 src
        img["src"] = src
        if "data-src" in img.attrs:
            del img["data-src"]

    return downloaded


def _parse_content(soup: BeautifulSoup, image_dir: Path | None = None) -> str:
    """从 BeautifulSoup 对象提取正文并转为 Markdown"""
    content_el = soup.select_one("#js_content")
    if not content_el:
        return ""

    # 下载图片（在转 Markdown 之前，这样输出的是本地路径）
    if image_dir:
        n = _download_images(soup, image_dir)
        if n > 0:
            print(f"  🖼️  下载了 {n} 张图片")

    # 处理代码块
    code_blocks = []
    for el in content_el.select(".code-snippet__fix"):
        for line_idx in el.select(".code-snippet__line-index"):
            line_idx.decompose()

        pre = el.select_one("pre[data-lang]")
        lang = pre.get("data-lang", "") if pre else ""

        lines = []
        for code_tag in el.find_all("code"):
            text = code_tag.get_text()
            if re.match(r"^[ce]?ounter\(line", text):
                continue
            lines.append(text)

        if not lines:
            lines.append(el.get_text())

        placeholder = f"CODEBLOCK-PLACEHOLDER-{len(code_blocks)}"
        code_blocks.append({"lang": lang, "code": "\n".join(lines)})
        el.replace_with(soup.new_tag("p", string=placeholder))

    # 移除不需要的元素
    for sel in ("script", "style", ".qr_code_pc", ".reward_area"):
        for tag in content_el.select(sel):
            tag.decompose()

    # 处理图片（不下载，只保留原始链接）
    for img in content_el.find_all("img"):
        data_src = img.get("data-src")
        if data_src:
            img["src"] = data_src

    # 转换为 Markdown
    md = markdownify.markdownify(
        str(content_el),
        heading_style="ATX",
        bullets="-",
        convert=["p", "h1", "h2", "h3", "h4", "h5", "h6",
                 "strong", "em", "a", "img", "ul", "ol", "li",
                 "blockquote", "br", "hr", "table", "thead",
                 "tbody", "tr", "th", "td", "pre", "code"],
    )

    # 替换代码块占位符
    for i, block in enumerate(code_blocks):
        placeholder = f"CODEBLOCK-PLACEHOLDER-{i}"
        fenced = f"\n```{block['lang']}\n{block['code']}\n```\n"
        md = md.replace(placeholder, fenced)

    # 清洗格式
    md = md.replace("\u00a0", " ")
    md = re.sub(r"\n{4,}", "\n\n\n", md)
    md = re.sub(r"[ \t]+$", "", md, flags=re.MULTILINE)

    return md


def _extract_from_html(html_text: str, url: str, topics: list[str],
                        publish_time: str | None = None,
                        base_output_dir: Path | None = None) -> ExtractedArticle | None:
    """从 HTML 文本中提取文章"""
    soup = BeautifulSoup(html_text, "html.parser")

    # 提取元数据
    title_el = soup.select_one("#activity-name")
    title = title_el.get_text(strip=True) if title_el else ""

    author_el = soup.select_one("#js_name")
    author = author_el.get_text(strip=True) if author_el else ""

    account = author  # 公众号名通常就是作者

    if publish_time:
        pt = publish_time
    else:
        pt = _extract_publish_time(html_text)

    if not title:
        return None

    # 创建图片目录
    image_dir = None
    if base_output_dir:
        safe_title = re.sub(r'[\\/?%*:|"<>]', "_", title)[:60]
        image_dir = base_output_dir / f"{safe_title}_images"

    # 提取正文
    md = _parse_content(soup, image_dir=image_dir)
    if not md:
        return None

    return ExtractedArticle(
        title=title,
        author=author,
        account=account,
        publish_time=pt,
        source_url=url,
        markdown=md,
        topics=topics,
    )


def extract_article_http(url: str, topics: list[str],
                         publish_time: str | None = None,
                         base_output_dir: Path | None = None) -> ExtractedArticle | None:
    """使用 curl subprocess 提取文章（绕过 Python HTTP 库的 TLS 指纹检测），最多重试 3 次"""
    url = _normalize_wechat_url(url)
    if not url.startswith("https://mp.weixin.qq.com/"):
        return None

    for attempt in range(3):
        try:
            cmd = [
                "curl", "-4", "-s", "--max-time", "120", "-L",
                "--connect-timeout", "15",
                "--speed-time", "15", "--speed-limit", "512",
                "-H", "Referer: https://mp.weixin.qq.com/",
                "-H", "User-Agent: Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                url,
            ]
            result = subprocess_module.run(cmd, capture_output=True, text=True, timeout=130)
            if result.returncode != 0:
                if attempt < 2:
                    print(f"  [!] curl rc={result.returncode}，第{attempt+2}次重试...")
                    continue
                print(f"  [!] curl 返回失败: rc={result.returncode}，放弃")
                return None
            if not result.stdout.strip():
                if attempt < 2:
                    print(f"  [!] curl 返回空，第{attempt+2}次重试...")
                    continue
                print(f"  [!] curl 返回空，放弃")
                return None
            return _extract_from_html(result.stdout, url, topics, publish_time=publish_time, base_output_dir=base_output_dir)
        except subprocess_module.TimeoutExpired:
            if attempt < 2:
                print(f"  [!] curl 超时，第{attempt+2}次重试...")
                continue
            print(f"  [!] curl 多次超时，放弃")
            return None
        except FileNotFoundError:
            print(f"  [!] 系统未安装 curl")
            return None
        except Exception as e:
            if attempt < 2:
                print(f"  [!] 失败: {e}，第{attempt+2}次重试...")
                continue
            print(f"  [!] HTTP 提取多次失败: {e}")
            return None


async def extract_article_camoufox(url: str, topics: list[str],
                                   publish_time: str | None = None,
                                   base_output_dir: Path | None = None) -> ExtractedArticle | None:
    """使用 Camoufox 浏览器提取文章"""
    if not HAS_CAMOUFOX:
        return None

    print(f"  🌐 使用 Camoufox 提取: {url}")

    try:
        async with AsyncCamoufox(headless=True) as browser:
            page = await browser.new_page()
            await page.goto(url, wait_until="domcontentloaded")

            try:
                await page.wait_for_selector("#js_content", timeout=10000)
            except Exception:
                pass

            await asyncio.sleep(2)
            html_text = await page.content()
            return _extract_from_html(html_text, url, topics, publish_time=publish_time, base_output_dir=base_output_dir)
    except Exception as e:
        print(f"  [!] Camoufox 提取失败: {e}")
        return None


async def extract_article(url: str, topics: list[str],
                          publish_time: str | None = None,
                          base_output_dir: Path | None = None) -> ExtractedArticle | None:
    """提取单篇文章，优先 HTTP，失败再用 Camoufox"""
    url = _normalize_wechat_url(url)
    print(f"  🌐 正在提取: {url[:80]}...")

    # 第一步：尝试简单 HTTP（快、不需要浏览器）
    result = extract_article_http(url, topics, publish_time=publish_time, base_output_dir=base_output_dir)
    if result:
        print(f"  ✅ HTTP 提取成功: {result.title[:50]}")
        return result

    # 第二步：HTTP 失败，尝试 Camoufox（仅当已安装且有二进制时）
    if _camoufox_ready():
        print(f"  🔄 HTTP 失败，尝试 Camoufox...")
        result = await extract_article_camoufox(url, topics, publish_time=publish_time, base_output_dir=base_output_dir)
        if result:
            print(f"  ✅ Camoufox 提取成功: {result.title[:50]}")
            return result

    print(f"  ❌ 提取失败: {url[:80]}")
    return None


def build_markdown(article: ExtractedArticle) -> str:
    """构建最终的 Markdown 文件内容（含 frontmatter）"""
    lines = ["---"]
    lines.append(f'title: "{article.title}"')
    if article.author:
        lines.append(f'author: "{article.author}"')
    if article.account:
        lines.append(f'account: "{article.account}"')
    if article.publish_time:
        lines.append(f'date: "{article.publish_time}"')
    lines.append(f'source: "{article.source_url}"')
    if article.topics:
        tags = ", ".join(f'"{t}"' for t in article.topics)
        lines.append(f"tags: [{tags}]")
    lines.append("---")
    lines.append("")
    lines.append(f"# {article.title}")
    lines.append("")
    lines.append(article.markdown)
    lines.append("")

    return "\n".join(lines)


def save_article(article: ExtractedArticle, base_dir: Path) -> Path:
    """保存文章到指定目录"""
    # 安全化文件名
    safe_title = re.sub(r'[\\/?%*: |"<>]', "_", article.title)[:80]
    date_prefix = ""
    if article.publish_time:
        date_prefix = article.publish_time[:10].replace("-", "-") + "_"

    filename = f"{date_prefix}{safe_title}.md"

    article_dir = base_dir / article.account if article.account else base_dir
    article_dir.mkdir(parents=True, exist_ok=True)

    md_path = article_dir / filename
    md_content = build_markdown(article)
    md_path.write_text(md_content, encoding="utf-8")

    return md_path
