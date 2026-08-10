from flask import Flask, request, jsonify
from flask_cors import CORS
import instaloader
import logging
from datetime import datetime

app = Flask(__name__)
CORS(app)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Store sessions in memory (for single user)
active_session = None

@app.route('/')
def home():
    return jsonify({
        "status": "ok",
        "message": "Instagram Downloader API with Login Support",
        "version": "4.0.0",
        "hasSession": active_session is not None
    })

@app.route('/login', methods=['POST'])
def login():
    global active_session
    
    try:
        data = request.get_json()
        username = data.get('username')
        password = data.get('password')
        
        if not username or not password:
            return jsonify({
                "success": False,
                "error": "Username and password required"
            }), 400
        
        logger.info(f"Login attempt for user: {username}")
        
        L = instaloader.Instaloader()
        
        try:
            L.login(username, password)
            active_session = {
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
            
        except instaloader.exceptions.BadCredentialsException:
            return jsonify({
                "success": False,
                "error": "نام کاربری یا رمز عبور اشتباه است"
            }), 401
            
        except instaloader.exceptions.TwoFactorAuthRequiredException:
            return jsonify({
                "success": False,
                "error": "نیاز به تایید دو مرحله‌ای دارید"
            }), 401
            
    except Exception as e:
        logger.exception(f"Login error: {e}")
        return jsonify({
            "success": False,
            "error": str(e)
        }), 500

@app.route('/logout', methods=['POST'])
def logout():
    global active_session
    active_session = None
    
    return jsonify({
        "success": True,
        "message": "Logged out"
    })

@app.route('/download', methods=['POST'])
def download():
    global active_session
    
    try:
        if not active_session:
            return jsonify({
                "success": False,
                "error": "لطفاً ابتدا وارد حساب اینستاگرام شوید"
            }), 401
        
        data = request.get_json()
        post_url = data.get('url')
        
        logger.info(f"Download request: {post_url}")
        
        if not post_url:
            return jsonify({
                "success": False,
                "error": "URL is required"
            }), 400
        
        shortcode = extract_shortcode(post_url)
        if not shortcode:
            return jsonify({
                "success": False,
                "error": "Invalid Instagram URL"
            }), 400
        
        L = active_session['loader']
        
        try:
            post = instaloader.Post.from_shortcode(L.context, shortcode)
            
            media_items = []
            caption = post.caption if post.caption else ""
            
            # Check if carousel
            if post.typename == 'GraphSidecar':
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
            active_session = None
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
    import re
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

if __name__ == '__main__':
    import os
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port)
