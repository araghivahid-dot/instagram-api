from flask import Flask, request, jsonify
from flask_cors import CORS
import instaloader
import logging
from datetime import datetime
import re
import requests

app = Flask(__name__)
CORS(app)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

active_sessions = {}

@app.route('/')
def home():
    return jsonify({
        "status": "ok",
        "message": "Instagram Downloader API",
        "version": "6.0.0",
        "activeSessions": len(active_sessions)
    })

@app.route('/login-with-cookies', methods=['POST'])
def login_with_cookies():
    try:
        data = request.get_json()
        cookies_input = data.get('cookies', '')
        
        logger.info(f"Login attempt with cookies length: {len(cookies_input)}")
        
        if not cookies_input:
            return jsonify({
                "success": False,
                "error": "Cookies required"
            }), 400
        
        # Parse cookies
        cookie_dict = parse_cookies(cookies_input)
        
        # Extract important values
        sessionid = cookie_dict.get('sessionid', '')
        ds_user_id = cookie_dict.get('ds_user_id', '')
        csrftoken = cookie_dict.get('csrftoken', '')
        
        logger.info(f"sessionid: {sessionid[:20] if sessionid else 'missing'}...")
        logger.info(f"ds_user_id: {ds_user_id}")
        logger.info(f"csrftoken: {csrftoken[:20] if csrftoken else 'missing'}...")
        
        if not sessionid:
            return jsonify({
                "success": False,
                "error": "sessionid not found"
            }), 400
        
        # Create Instaloader
        L = instaloader.Instaloader()
        
        # Set all cookies
        for key, value in cookie_dict.items():
            L.context._session.cookies.set(
                key, 
                value, 
                domain='.instagram.com',
                path='/'
            )
        
        # Set additional headers
        L.context._session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Linux; Android 11; Pixel 5) AppleWebKit/537.36',
            'X-CSRFToken': csrftoken,
            'X-Instagram-AJAX': '1',
            'X-Requested-With': 'XMLHttpRequest',
        })
        
        # Store session with cookies string as key
        session_key = sessionid
        active_sessions[session_key] = {
            'loader': L,
            'username': ds_user_id if ds_user_id else 'user',
            'cookies': cookie_dict,
            'logged_in_at': datetime.now().isoformat()
        }
        
        logger.info(f"Session stored with key: {session_key[:20]}...")
        
        return jsonify({
            "success": True,
            "message": "Login successful",
            "username": ds_user_id if ds_user_id else 'user',
            "sessionKey": session_key
        })
            
    except Exception as e:
        logger.exception(f"Login error: {e}")
        return jsonify({
            "success": False,
            "error": f"Login error: {str(e)}"
        }), 500

@app.route('/logout', methods=['POST'])
def logout():
    active_sessions.clear()
    return jsonify({"success": True})

@app.route('/download', methods=['POST'])
def download():
    try:
        data = request.get_json()
        post_url = data.get('url')
        sessionid = data.get('sessionid')
        
        logger.info(f"Download: {post_url}")
        logger.info(f"Session: {sessionid[:20] if sessionid else 'None'}...")
        
        if not post_url:
            return jsonify({"success": False, "error": "URL required"}), 400
        
        if not sessionid:
            return jsonify({"success": False, "error": "Please login first"}), 401
        
        # Find session
        session_data = None
        for key, value in active_sessions.items():
            if key == sessionid or key.startswith(sessionid[:20]):
                session_data = value
                break
        
        if not session_data:
            logger.error(f"Session not found. Available sessions: {list(active_sessions.keys())}")
            return jsonify({"success": False, "error": "Session expired"}), 401
        
        shortcode = extract_shortcode(post_url)
        if not shortcode:
            return jsonify({"success": False, "error": "Invalid URL"}), 400
        
        L = session_data['loader']
        
        logger.info(f"Fetching post: {shortcode}")
        
        try:
            post = instaloader.Post.from_shortcode(L.context, shortcode)
            
            media_items = []
            caption = post.caption or ""
            
            if post.typename == 'GraphSidecar':
                for node in post.get_sidecar_nodes():
                    media_items.append({
                        "type": "video" if node.is_video else "image",
                        "url": node.video_url if node.is_video else node.display_url,
                        "thumbnailUrl": node.display_url if node.is_video else None
                    })
            else:
                media_items.append({
                    "type": "video" if post.is_video else "image",
                    "url": post.video_url if post.is_video else post.url,
                    "thumbnailUrl": post.url if post.is_video else None
                })
            
            logger.info(f"Success! Found {len(media_items)} items")
            
            return jsonify({
                "success": True,
                "data": {
                    "caption": caption,
                    "mediaItems": media_items
                }
            })
            
        except Exception as e:
            logger.exception(f"Post fetch error: {e}")
            return jsonify({
                "success": False,
                "error": f"Failed to fetch post: {str(e)}"
            }), 500
        
    except Exception as e:
        logger.exception(f"Download error: {e}")
        return jsonify({"success": False, "error": str(e)}), 500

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
