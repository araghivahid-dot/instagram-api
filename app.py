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

# Store sessions (for production use Redis or database)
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
        cookies = data.get('cookies')
        sessionid = data.get('sessionid')
        
        if not cookies or not sessionid:
            return jsonify({
                "success": False,
                "error": "Cookies and sessionid required"
            }), 400
        
        logger.info(f"Login attempt with sessionid: {sessionid[:10]}...")
        
        # Create Instaloader instance
        L = instaloader.Instaloader()
        
        # Load session from cookies
        try:
            # Extract username from cookies
            username = extract_username_from_cookies(cookies)
            
            if not username:
                return jsonify({
                    "success": False,
                    "error": "Could not extract username from cookies"
                }), 400
            
            # Set session manually
            L.context._session.cookies.update(parse_cookies(cookies))
            L.context.username = username
            
            # Test if session is valid by trying to get user info
            profile = instaloader.Profile.from_username(L.context, username)
            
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
            return jsonify({
                "success": False,
                "error": "کوکی‌های ارسال شده نامعتبر است"
            }), 401
            
    except Exception as e:
        logger.exception(f"Login error: {e}")
        return jsonify({
            "success": False,
            "error": str(e)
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
        
        if not post_url:
            return jsonify({
                "success": False,
                "error": "URL is required"
            }), 400
        
        # Check if we have an active session
        if not sessionid or sessionid not in active_sessions:
            return jsonify({
                "success": False,
                "error": "لطفاً ابتدا وارد حساب خود شوید"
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
            
            # Check if carousel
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
                # Single post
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
            
        except instaloader.exceptions.LoginRequiredException:
            # Session expired
            if sessionid in active_sessions:
                del active_sessions[sessionid]
            
            return jsonify({
                "success": False,
                "error": "Session expired. Please login again"
            }), 401
            
        except Exception as e:
            logger.exception(f"Download error: {e}")
            return jsonify({
                "success": False,
                "error": str(e)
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

def extract_username_from_cookies(cookies):
    """Extract username from ds_user_id or other cookie values"""
    patterns = [
        r'ds_user_id=([^;]+)',
        r'sessionid=([^;]+)'
    ]
    
    for pattern in patterns:
        match = re.search(pattern, cookies)
        if match:
            # For now return the match, in production you'd fetch username via API
            return match.group(1)
    return None

def parse_cookies(cookie_string):
    """Parse cookie string into dictionary"""
    cookies = {}
    for item in cookie_string.split(';'):
        item = item.strip()
        if '=' in item:
            key, value = item.split('=', 1)
            cookies[key] = value
    return cookies

if __name__ == '__main__':
    import os
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port)
