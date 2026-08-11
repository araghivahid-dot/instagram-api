from flask import Flask, request, jsonify
from flask_cors import CORS
import instaloader
import logging
from datetime import datetime
import re

app = Flask(__name__)
CORS(app)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

active_sessions = {}

@app.route('/')
def home():
    return jsonify({
        "status": "ok",
        "message": "Instagram Downloader API with Cookie Support",
        "version": "5.0.0",
        "activeSessions": len(active_sessions)
    })

@app.route('/login-with-cookies', methods=['POST'])
def login_with_cookies():
    try:
        data = request.get_json()
        cookies_input = data.get('cookies', '')
        
        logger.info(f"Login attempt with cookies: {cookies_input[:50]}...")
        
        if not cookies_input:
            return jsonify({
                "success": False,
                "error": "Cookies required"
            }), 400
        
        # Extract sessionid from cookies string
        sessionid = extract_cookie_value(cookies_input, 'sessionid')
        ds_user_id = extract_cookie_value(cookies_input, 'ds_user_id')
        
        if not sessionid:
            return jsonify({
                "success": False,
                "error": "sessionid not found in cookies"
            }), 400
        
        logger.info(f"Extracted sessionid: {sessionid[:20]}...")
        logger.info(f"Extracted ds_user_id: {ds_user_id}")
        
        # Create Instaloader instance
        L = instaloader.Instaloader()
        
        # Parse all cookies
        cookie_dict = parse_cookies(cookies_input)
        
        # Set cookies to session
        for key, value in cookie_dict.items():
            L.context._session.cookies.set(key, value, domain='.instagram.com', path='/')
        
        # Set username if available
        if ds_user_id:
            L.context.username = ds_user_id
        
        # Test session by getting profile
        try:
            if ds_user_id:
                profile = instaloader.Profile.from_username(L.context, ds_user_id)
                username = profile.username
            else:
                # Try to get own profile
                username = ds_user_id if ds_user_id else "user"
            
            # Store session
            active_sessions[sessionid] = {
                'loader': L,
                'username': username,
                'logged_in_at': datetime.now().isoformat()
            }
            
            logger.info(f"Login successful for: {username}")
            
            return jsonify({
                "success": True,
                "message": "Login successful",
                "username": username
            })
            
        except Exception as e:
            logger.exception(f"Session validation failed: {e}")
            
            # Try to still save session even if validation failed
            active_sessions[sessionid] = {
                'loader': L,
                'username': ds_user_id if ds_user_id else 'user',
                'logged_in_at': datetime.now().isoformat()
            }
            
            return jsonify({
                "success": True,
                "message": "Login successful (validation skipped)",
                "username": ds_user_id if ds_user_id else 'user'
            })
            
    except Exception as e:
        logger.exception(f"Login error: {e}")
        return jsonify({
            "success": False,
            "error": f"Login failed: {str(e)}"
        }), 500

@app.route('/logout', methods=['POST'])
def logout():
    global active_sessions
    active_sessions.clear()
    return jsonify({
        "success": True,
        "message": "Logged out"
    })

@app.route('/download', methods=['POST'])
def download():
    try:
        data = request.get_json()
        post_url = data.get('url')
        sessionid = data.get('sessionid')
        
        logger.info(f"Download request: {post_url}")
        logger.info(f"Using sessionid: {sessionid[:20] if sessionid else 'None'}...")
        
        if not post_url:
            return jsonify({
                "success": False,
                "error": "URL is required"
            }), 400
        
        if not sessionid or sessionid not in active_sessions:
            return jsonify({
                "success": False,
                "error": "Please login first"
            }), 401
        
        shortcode = extract_shortcode(post_url)
        if not shortcode:
            return jsonify({
                "success": False,
                "error": "Invalid Instagram URL"
            }), 400
        
        L = active_sessions[sessionid]['loader']
        
        try:
            post = instaloader.Post.from_shortcode(L.context, shortcode)
            
            media_items = []
            caption = post.caption if post.caption else ""
            
            if post.typename == 'GraphSidecar':
                logger.info("Processing carousel post")
                for node in post.get_sidecar_nodes():
                    if node.is_video:
                        media_items.append({
                            "type": "video",
                            "url": node.video_url,
                            "thumbnailUrl": node.display_url
                        })
                    else:
                        media_items.append({
                            "type": "image",
                            "url": node.display_url,
                            "thumbnailUrl": None
                        })
            else:
                if post.is_video:
                    media_items.append({
                        "type": "video",
                        "url": post.video_url,
                        "thumbnailUrl": post.url
                    })
                else:
                    media_items.append({
                        "type": "image",
                        "url": post.url,
                        "thumbnailUrl": None
                    })
            
            logger.info(f"Found {len(media_items)} media items")
            
            return jsonify({
                "success": True,
                "data": {
                    "caption": caption,
                    "mediaItems": media_items
                }
            })
            
        except Exception as e:
            logger.exception(f"Download error: {e}")
            
            if sessionid in active_sessions:
                del active_sessions[sessionid]
            
            return jsonify({
                "success": False,
                "error": f"Download failed: {str(e)}"
            }), 500
        
    except Exception as e:
        logger.exception(f"Error: {e}")
        return jsonify({
            "success": False,
            "error": str(e)
        }), 500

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

def extract_cookie_value(cookies_string, cookie_name):
    """Extract specific cookie value from cookie string"""
    pattern = f'{cookie_name}=([^;]+)'
    match = re.search(pattern, cookies_string)
    if match:
        return match.group(1).strip()
    return None

def parse_cookies(cookie_string):
    """Parse cookie string into dictionary"""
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
