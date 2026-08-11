from flask import Flask, request, jsonify
from flask_cors import CORS
import requests
import logging
from datetime import datetime
import re
import json
import urllib.parse

app = Flask(__name__)
CORS(app)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

active_sessions = {}

@app.route('/')
def home():
    return jsonify({
        "status": "ok",
        "message": "Instagram Downloader API (Page HTML & Direct Session)",
        "version": "9.0.0",
        "activeSessions": len(active_sessions)
    })

@app.route('/login-with-cookies', methods=['POST'])
def login_with_cookies():
    try:
        data = request.get_json() or {}
        cookies_input = data.get('cookies', '')
        
        logger.info(f"Login request with cookies length: {len(cookies_input)}")
        
        if not cookies_input:
            return jsonify({"success": False, "error": "Cookies required"}), 400
        
        cookie_dict = parse_cookies(cookies_input)
        sessionid = cookie_dict.get('sessionid', '')
        ds_user_id = cookie_dict.get('ds_user_id', '')
        
        if not sessionid:
            return jsonify({"success": False, "error": "sessionid not found in cookies"}), 400
        
        session_key = sessionid
        active_sessions[session_key] = {
            'cookie_string': cookies_input,
            'cookie_dict': cookie_dict,
            'username': ds_user_id or 'user',
            'logged_in_at': datetime.now().isoformat()
        }
        
        logger.info(f"Session saved for user ID: {ds_user_id}")
        
        return jsonify({
            "success": True,
            "message": "Login successful",
            "username": ds_user_id or 'user',
            "sessionKey": session_key
        })
            
    except Exception as e:
        logger.exception(f"Login error: {e}")
        return jsonify({"success": False, "error": str(e)}), 500

@app.route('/logout', methods=['POST'])
def logout():
    active_sessions.clear()
    return jsonify({"success": True})

@app.route('/download', methods=['POST'])
def download():
    try:
        data = request.get_json() or {}
        post_url = data.get('url', '')
        sessionid = data.get('sessionid', '')
        
        logger.info(f"Download request: {post_url}")
        
        if not post_url:
            return jsonify({"success": False, "error": "URL required"}), 400
        
        if not sessionid:
            return jsonify({"success": False, "error": "Please login first"}), 401
        
        # Find session
        session_data = None
        for key, value in active_sessions.items():
            if sessionid in key or key in sessionid:
                session_data = value
                break
        
        if not session_data:
            return jsonify({"success": False, "error": "نشست منقضی شده. لطفاً دوباره وارد شوید"}), 401
        
        shortcode, media_type = extract_shortcode_and_type(post_url)
        if not shortcode:
            return jsonify({"success": False, "error": "لینک نامعتبر است"}), 400
        
        # Fetch media
        result = fetch_media_smart(shortcode, media_type, session_data['cookie_dict'])
        
        if result and result.get('success'):
            return jsonify(result)
        else:
            error_msg = result.get('error') if result else "امکان دریافت فایل پست وجود ندارد"
            return jsonify({"success": False, "error": error_msg}), 400
            
    except Exception as e:
        logger.exception(f"Download error: {e}")
        return jsonify({"success": False, "error": str(e)}), 500

def fetch_media_smart(shortcode, url_type, cookie_dict):
    session = requests.Session()
    
    for k, v in cookie_dict.items():
        session.cookies.set(k, v, domain='.instagram.com')
        
    csrftoken = cookie_dict.get('csrftoken', '')
    
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36',
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8',
        'Accept-Language': 'en-US,en;q=0.9',
        'X-CSRFToken': csrftoken,
        'X-IG-App-ID': '936619743392459',
        'X-Requested-With': 'XMLHttpRequest',
        'Sec-Fetch-Site': 'same-origin',
        'Sec-Fetch-Mode': 'navigate',
    }

    # Method 1: Fetch Full Page HTML directly with user session
    page_urls = [
        f"https://www.instagram.com/{url_type}/{shortcode}/",
        f"https://www.instagram.com/p/{shortcode}/"
    ]
    
    for target_url in page_urls:
        try:
            logger.info(f"Fetching page: {target_url}")
            res = session.get(target_url, headers=headers, timeout=15)
            logger.info(f"Page response status: {res.status_code}")
            
            if res.status_code == 200:
                parsed = parse_page_html(res.text)
                if parsed and parsed.get('mediaItems'):
                    return {"success": True, "data": parsed}
        except Exception as e:
            logger.error(f"Error fetching page {target_url}: {e}")

    # Method 2: Embed Endpoint
    try:
        embed_url = f"https://www.instagram.com/p/{shortcode}/embed/captioned/"
        logger.info(f"Fetching Embed: {embed_url}")
        res = session.get(embed_url, headers=headers, timeout=15)
        if res.status_code == 200:
            parsed = parse_embed_html(res.text)
            if parsed and parsed.get('mediaItems'):
                return {"success": True, "data": parsed}
    except Exception as e:
        logger.error(f"Error fetching embed: {e}")

    return {"success": False, "error": "دانلود انجام نشد. پست ممکن است حذف شده یا خصوصی باشد."}

def parse_page_html(html):
    media_items = []
    caption = ""

    # Try extracting json scripts inside HTML
    script_pattern = r'<script type="application/json" data-sjs>({.*?})</script>'
    matches = re.findall(script_pattern, html, re.DOTALL)
    
    for m in matches:
        try:
            if 'video_versions' in m or 'display_url' in m or 'video_url' in m:
                data = json.loads(m)
                extracted = search_json_recursive(data)
                if extracted and extracted.get('mediaItems'):
                    return extracted
        except Exception:
            pass

    # Regex extraction directly from page source
    # 1. Video URLs
    video_matches = re.findall(r'"video_versions":\s*\[(.*?)\]', html, re.DOTALL)
    for vm in video_matches:
        urls = re.findall(r'"url":\s*"([^"]+)"', vm)
        if urls:
            media_items.append({
                "type": "video",
                "url": urls[0].replace('\\u0026', '&').replace('\\/', '/'),
                "thumbnailUrl": None
            })
            break

    if not media_items:
        # Check direct video_url pattern
        direct_videos = re.findall(r'"video_url":\s*"([^"]+)"', html)
        for dv in direct_videos:
            media_items.append({
                "type": "video",
                "url": dv.replace('\\u0026', '&').replace('\\/', '/'),
                "thumbnailUrl": None
            })
            break

    if not media_items:
        # Check image versions / display_url
        display_urls = re.findall(r'"display_url":\s*"([^"]+)"', html)
        if display_urls:
            media_items.append({
                "type": "image",
                "url": display_urls[0].replace('\\u0026', '&').replace('\\/', '/'),
                "thumbnailUrl": None
            })

    # Caption extraction
    caption_match = re.search(r'"caption":\s*{\s*"text":\s*"([^"]+)"', html)
    if caption_match:
        caption = caption_match.group(1).encode('utf-8').decode('unicode-escape', errors='ignore')

    if media_items:
        return {
            "caption": caption,
            "mediaItems": deduplicate_media(media_items)
        }
    return None

def parse_embed_html(html):
    media_items = []
    
    # Video extraction from embed
    videos = re.findall(r'"video_url":"([^"]+)"', html)
    for v in videos:
        media_items.append({
            "type": "video",
            "url": v.replace('\\u0026', '&').replace('\\/', '/'),
            "thumbnailUrl": None
        })
        
    if not media_items:
        images = re.findall(r'"display_url":"([^"]+)"', html)
        for img in images:
            url = img.replace('\\u0026', '&').replace('\\/', '/')
            if 'cdninstagram' in url or 'fbcdn' in url:
                media_items.append({
                    "type": "image",
                    "url": url,
                    "thumbnailUrl": None
                })
                break

    if media_items:
        return {
            "caption": "",
            "mediaItems": deduplicate_media(media_items)
        }
    return None

def search_json_recursive(data):
    media_items = []
    caption = ""

    def search_node(node):
        nonlocal caption
        if isinstance(node, dict):
            if 'video_versions' in node and isinstance(node['video_versions'], list):
                v_url = node['video_versions'][0].get('url', '')
                if v_url:
                    media_items.append({
                        "type": "video",
                        "url": v_url.replace('\\u0026', '&').replace('\\/', '/'),
                        "thumbnailUrl": None
                    })
            elif 'display_url' in node and not media_items:
                i_url = node.get('display_url', '')
                if i_url:
                    media_items.append({
                        "type": "image",
                        "url": i_url.replace('\\u0026', '&').replace('\\/', '/'),
                        "thumbnailUrl": None
                    })

            if 'caption' in node and isinstance(node['caption'], dict):
                caption = node['caption'].get('text', caption)

            for key, val in node.items():
                search_node(val)
        elif isinstance(node, list):
            for item in node:
                search_node(item)

    search_node(data)
    if media_items:
        return {
            "caption": caption,
            "mediaItems": deduplicate_media(media_items)
        }
    return None

def deduplicate_media(items):
    seen = set()
    result = []
    for item in items:
        url = item['url']
        if url not in seen:
            seen.add(url)
            result.append(item)
    return result

def extract_shortcode_and_type(url):
    match = re.search(r'instagram\.com/(p|reel|tv)/([A-Za-z0-9_-]+)', url)
    if match:
        return match.group(2), match.group(1)
    return None, "p"

def parse_cookies(cookie_string):
    cookies = {}
    for item in cookie_string.split(';'):
        item = item.strip()
        if '=' in item:
            key, value = item.split('=', 1)
            cookies[key.strip()] = value.strip()
    return cookies

if __name__ == '__main__':
    import os
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port)
