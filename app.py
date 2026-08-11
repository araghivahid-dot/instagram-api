from flask import Flask, request, jsonify
from flask_cors import CORS
import requests
import logging
from datetime import datetime
import re
import json

app = Flask(__name__)
CORS(app)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

active_sessions = {}

@app.route('/')
def home():
    return jsonify({
        "status": "ok",
        "message": "Instagram Downloader API (Direct Session)",
        "version": "8.0.0",
        "activeSessions": len(active_sessions)
    })

@app.route('/login-with-cookies', methods=['POST'])
def login_with_cookies():
    try:
        data = request.get_json()
        cookies_input = data.get('cookies', '')
        
        logger.info(f"Login with cookies length: {len(cookies_input)}")
        
        if not cookies_input:
            return jsonify({"success": False, "error": "Cookies required"}), 400
        
        cookie_dict = parse_cookies(cookies_input)
        sessionid = cookie_dict.get('sessionid', '')
        ds_user_id = cookie_dict.get('ds_user_id', '')
        
        if not sessionid:
            return jsonify({"success": False, "error": "sessionid not found"}), 400
        
        # Store full raw cookies
        session_key = sessionid
        active_sessions[session_key] = {
            'cookie_string': cookies_input,
            'cookie_dict': cookie_dict,
            'username': ds_user_id or 'user',
            'logged_in_at': datetime.now().isoformat()
        }
        
        logger.info(f"Session saved for user: {ds_user_id}")
        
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
        data = request.get_json()
        post_url = data.get('url', '')
        sessionid = data.get('sessionid', '')
        
        logger.info(f"Download request: {post_url}")
        
        if not post_url:
            return jsonify({"success": False, "error": "URL required"}), 400
        
        if not sessionid:
            return jsonify({"success": False, "error": "Please login"}), 401
        
        # Find session
        session_data = None
        for key, value in active_sessions.items():
            if sessionid in key or key in sessionid:
                session_data = value
                break
        
        if not session_data:
            return jsonify({"success": False, "error": "نشست منقضی شده. لطفاً دوباره وارد شوید"}), 401
        
        shortcode = extract_shortcode(post_url)
        if not shortcode:
            return jsonify({"success": False, "error": "لینک نامعتبر است"}), 400
        
        # Make direct HTTP request using user's cookies
        result = fetch_media_direct(shortcode, session_data['cookie_dict'])
        
        if result and result.get('success'):
            return jsonify(result)
        else:
            error_msg = result.get('error') if result else "امکان دریافت اطلاعات پست وجود ندارد"
            return jsonify({"success": False, "error": error_msg}), 500
            
    except Exception as e:
        logger.exception(f"Download error: {e}")
        return jsonify({"success": False, "error": str(e)}), 500

def fetch_media_direct(shortcode, cookie_dict):
    session = requests.Session()
    
    # Set cookies
    for k, v in cookie_dict.items():
        session.cookies.set(k, v, domain='.instagram.com')
        
    csrftoken = cookie_dict.get('csrftoken', '')
    
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8',
        'Accept-Language': 'en-US,en;q=0.9',
        'X-CSRFToken': csrftoken,
        'X-IG-App-ID': '936619743392459',
        'X-Requested-With': 'XMLHttpRequest',
        'Referer': f'https://www.instagram.com/p/{shortcode}/'
    }
    
    # Method 1: Web JSON Endpoint
    try:
        url = f"https://www.instagram.com/p/{shortcode}/?__a=1&__d=dis"
        logger.info(f"Direct request to: {url}")
        
        res = session.get(url, headers=headers, timeout=15)
        logger.info(f"Response status: {res.status_code}")
        
        if res.status_code == 200:
            data = res.json()
            items = parse_instagram_json(data)
            if items:
                return items
    except Exception as e:
        logger.error(f"Method 1 failed: {e}")

    # Method 2: Embed Page HTML Parsing
    try:
        embed_url = f"https://www.instagram.com/p/{shortcode}/embed/captioned/"
        logger.info(f"Fallback request to embed: {embed_url}")
        
        res = session.get(embed_url, headers=headers, timeout=15)
        if res.status_code == 200:
            items = parse_embed_html(res.text)
            if items:
                return items
    except Exception as e:
        logger.error(f"Method 2 failed: {e}")
        
    return {"success": False, "error": "دریافت اطلاعات پست ناموفق بود (ممکن است پست خصوصی باشد)"}

def parse_instagram_json(data):
    try:
        media_items = []
        caption = ""
        
        # Navigate json structure
        items = data.get('items', [])
        if not items:
            items = [data.get('graphql', {}).get('shortcode_media', {})]
            
        if not items or not items[0]:
            return None
            
        item = items[0]
        
        # Extract caption
        caption_data = item.get('caption')
        if isinstance(caption_data, dict):
            caption = caption_data.get('text', '')
        elif item.get('edge_media_to_caption'):
            edges = item.get('edge_media_to_caption', {}).get('edges', [])
            if edges:
                caption = edges[0].get('node', {}).get('text', '')

        # Check Carousel (Carousel/Sidecar)
        carousel_media = item.get('carousel_media') or item.get('edge_sidecar_to_children', {}).get('edges', [])
        
        if carousel_media:
            for sub in carousel_media:
                node = sub.get('node', sub)
                is_video = node.get('media_type') == 2 or node.get('is_video') or 'video_versions' in node
                
                url = ""
                if is_video:
                    video_versions = node.get('video_versions', [])
                    url = video_versions[0].get('url') if video_versions else node.get('video_url', '')
                else:
                    image_versions = node.get('image_versions2', {}).get('candidates', [])
                    url = image_versions[0].get('url') if image_versions else node.get('display_url', '')

                if url:
                    media_items.append({
                        "type": "video" if is_video else "image",
                        "url": url,
                        "thumbnailUrl": None
                    })
        else:
            is_video = item.get('media_type') == 2 or item.get('is_video') or 'video_versions' in item
            url = ""
            if is_video:
                video_versions = item.get('video_versions', [])
                url = video_versions[0].get('url') if video_versions else item.get('video_url', '')
            else:
                image_versions = item.get('image_versions2', {}).get('candidates', [])
                url = image_versions[0].get('url') if image_versions else item.get('display_url', '')

            if url:
                media_items.append({
                    "type": "video" if is_video else "image",
                    "url": url,
                    "thumbnailUrl": None
                })

        if media_items:
            return {
                "success": True,
                "data": {
                    "caption": caption,
                    "mediaItems": media_items
                }
            }
    except Exception as e:
        logger.error(f"Error parsing JSON: {e}")
    return None

def parse_embed_html(html):
    try:
        media_items = []
        video_pattern = r'"video_url":"([^"]+)"'
        videos = re.findall(video_pattern, html)
        for v in videos:
            media_items.append({"type": "video", "url": v.replace('\\/', '/'), "thumbnailUrl": None})
            
        if not media_items:
            image_pattern = r'"display_url":"([^"]+)"'
            images = re.findall(image_pattern, html)
            for img in images:
                url = img.replace('\\/', '/')
                if 'cdninstagram' in url or 'fbcdn' in url:
                    media_items.append({"type": "image", "url": url, "thumbnailUrl": None})
                    break

        if media_items:
            return {
                "success": True,
                "data": {
                    "caption": "",
                    "mediaItems": media_items
                }
            }
    except Exception as e:
        logger.error(f"Error parsing Embed HTML: {e}")
    return None

def extract_shortcode(url):
    patterns = [
        r'instagram\.com/p/([A-Za-z0-9_-]+)',
        r'instagram\.com/reel/([A-Za-z0-9_-]+)',
        r'instagram\.com/tv/([A-Za-z0-9_-]+)'
    ]
    for pattern in patterns:
        match = re.search(pattern, url)
        if match:
            return match.group(1)
    return None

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
