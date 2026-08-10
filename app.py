from flask import Flask, request, jsonify
from flask_cors import CORS
import instaloader
import os
import re

app = Flask(__name__)
CORS(app)

L = instaloader.Instaloader(
    download_video_thumbnails=False,
    download_geotags=False,
    download_comments=False,
    save_metadata=False,
    compress_json=False
)

@app.route('/')
def home():
    return jsonify({
        "status": "ok",
        "message": "Instagram Downloader API is running",
        "version": "1.0.0"
    })

@app.route('/download', methods=['POST'])
def download():
    try:
        data = request.get_json()
        post_url = data.get('url')
        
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
        
        post = instaloader.Post.from_shortcode(L.context, shortcode)
        
        media_items = []
        caption = post.caption if post.caption else ""
        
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
        
        return jsonify({
            "success": True,
            "data": {
                "caption": caption,
                "mediaItems": media_items
            }
        })
        
    except Exception as e:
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

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port)
