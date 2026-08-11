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
        "message": "Instagram Downloader API",
        "version": "7.0.0",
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
        csrftoken = cookie_dict.get('csrftoken', '')
        mid = cookie_dict.get('mid', '')
        ig_did = cookie_dict.get('ig_did', '')
        
        if not sessionid:
            return jsonify({"success": False, "error": "sessionid not found"}), 400
        
        # Create Instaloader with custom settings
        L = instaloader.Instaloader(
            quiet=True,
            download_pictures=False,
            download_videos=False,
            download_video_thumbnails=False,
            download_geotags=False,
            download_comments=False,
            save_metadata=False,
            compress_json=False,
            user_agent='Instagram 269.0.0.18.75 Android (30/11; 420dpi; 1080x2260; OnePlus; ONEPLUS A6003; OnePlus6; qcom; en_US; 458229237)'
        )
        
        # Set all cookies properly
        for key, value in cookie_dict.items():
            L.context._session.cookies.set(
                key, 
                value, 
                domain='.instagram.com',
                path='/'
            )
        
        # Set important headers
        L.context._session.headers.update({
            'User-Agent': 'Instagram 269.0.0.18.75 Android (30/11; 420dpi; 1080x2260; OnePlus; ONEPLUS A6003; OnePlus6; qcom; en_US; 458229237)',
            'Accept': '*/*',
            'Accept-Language': 'en-US',
            'Accept-Encoding': 'gzip, deflate',
            'X-IG-App-ID': '936619743392459',
            'X-IG-WWW-Claim': '0',
            'X-ASBD-ID': '198387',
            'X-CSRFToken': csrftoken,
            'X-Instagram-AJAX': '1006888497',
            'X-Requested-With': 'XMLHttpRequest',
        })
        
        # Set context username
        if ds_user_id:
            L.context.username = ds_user_id
        
        # Store session
        session_key = sessionid
        active_sessions[session_key] = {
            'loader': L,
            'username': ds_user_id or 'user',
            'cookies': cookie_dict,
            'logged_in_at': datetime.now().isoformat()
        }
        
        logger.info(f"Session created successfully for user: {ds_user_id}")
        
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
        post_url = data.get('url')
        sessionid = data.get('sessionid')
        
        logger.info(f"Download request: {post_url}")
        
        if not post_url:
            return jsonify({"success": False, "error": "URL required"}), 400
        
        if not sessionid:
            return jsonify({"success": False, "error": "Please login"}), 401
        
        # Find session
        session_data = None
        for key, value in active_sessions.items():
            if sessionid in key:
                session_data = value
                break
        
        if not session_data:
            return jsonify({"success": False, "error": "Session expired"}), 401
        
        shortcode = extract_shortcode(post_url)
        if not shortcode:
            return jsonify({"success": False, "error": "Invalid URL"}), 400
        
        L = session_data['loader']
        
        logger.info(f"Fetching post: {shortcode}")
        
        try:
            # Try to get post with error handling
            post = instaloader.Post.from_shortcode(L.context, shortcode)
            
            media_items = []
            caption = post.caption or ""
            
            # Get media URLs
            if post.typename == 'GraphSidecar':
                logger.info("Processing carousel")
                for node in post.get_sidecar_nodes():
                    try:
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
                    except Exception as e:
                        logger.error(f"Error processing node: {e}")
                        continue
            else:
                # Single post
                try:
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
                except Exception as e:
                    logger.error(f"Error getting media URL: {e}")
            
            if not media_items:
                return jsonify({"success": False, "error": "No media found"}), 404
            
            logger.info(f"Success! {len(media_items)} items")
            
            return jsonify({
                "success": True,
                "data": {
                    "caption": caption,
                    "mediaItems": media_items
                }
            })
            
        except instaloader.exceptions.QueryReturnedBadRequestException:
            logger.error("Bad request - possibly private post or session expired")
            return jsonify({
                "success": False,
                "error": "پست خصوصی است یا session منقضی شده"
            }), 403
            
        except instaloader.exceptions.LoginRequiredException:
            logger.error("Login required")
            if sessionid in active_sessions:
                del active_sessions[sessionid]
            return jsonify({
                "success": False,
                "error": "لطفاً دوباره وارد شوید"
            }), 401
            
        except Exception as e:
            logger.exception(f"Download error: {e}")
            return jsonify({
                "success": False,
                "error": f"خطا: {str(e)}"
            }), 500
        
    except Exception as e:
        logger.exception(f"Error: {e}")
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
