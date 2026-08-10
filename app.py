from flask import Flask, request, jsonify
from flask_cors import CORS
import requests
import re
import json
import logging

app = Flask(__name__)
CORS(app)

# Enable logging
logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger(__name__)

@app.route('/')
def home():
    return jsonify({
        "status": "ok",
        "message": "Instagram Downloader API is running",
        "version": "2.0.0"
    })

@app.route('/download', methods=['POST'])
def download():
    try:
        logger.info("Download request received")
        
        data = request.get_json()
        post_url = data.get('url')
        
        logger.info(f"URL received: {post_url}")
        
        if not post_url:
            logger.error("No URL provided")
            return jsonify({
                "success": False,
                "error": "URL is required"
            }), 400
        
        shortcode = extract_shortcode(post_url)
        logger.info(f"Shortcode extracted: {shortcode}")
        
        if not shortcode:
            logger.error("Invalid URL format")
            return jsonify({
                "success": False,
                "error": "Invalid Instagram URL"
            }), 400
        
        result = download_from_embed(shortcode)
        
        if result:
            logger.info("Download successful")
            return jsonify(result)
        
        logger.error("Could not fetch media")
        return jsonify({
            "success": False,
            "error": "Could not fetch media"
        }), 500
        
    except Exception as e:
        logger.exception(f"Error in download: {str(e)}")
        return jsonify({
            "success": False,
            "error": str(e)
        }), 500

def download_from_embed(shortcode):
    try:
        embed_url = f"https://www.instagram.com/p/{shortcode}/embed/captioned/"
        logger.info(f"Fetching embed URL: {embed_url}")
        
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
        }
        
        response = requests.get(embed_url, headers=headers, timeout=30)
        logger.info(f"Response status: {response.status_code}")
        
        if response.status_code != 200:
            logger.error(f"Bad response: {response.status_code}")
            return None
        
        html = response.text
        logger.info(f"HTML length: {len(html)}")
        
        media_items = []
        caption = ""
        
        # Extract video URLs
        video_pattern = r'"video_url":"([^"]+)"'
        videos = re.findall(video_pattern, html)
        logger.info(f"Found {len(videos)} videos")
        
        for video in videos:
            video_url = video.replace('\\/', '/')
            media_items.append({
                "type": "video",
                "url": video_url,
                "thumbnailUrl": None
            })
        
        # Extract image URLs if no videos
        if not media_items:
            image_pattern = r'"display_url":"([^"]+)"'
            images = re.findall(image_pattern, html)
            logger.info(f"Found {len(images)} images")
            
            seen = set()
            for image in images:
                image_url = image.replace('\\/', '/')
                if 'cdninstagram' in image_url or 'fbcdn' in image_url:
                    if image_url not in seen:
                        seen.add(image_url)
                        media_items.append({
                            "type": "image",
                            "url": image_url,
                            "thumbnailUrl": None
                        })
        
        # Extract caption
        caption_pattern = r'"edge_media_to_caption"[^}]*"text":"([^"]+)"'
        caption_match = re.search(caption_pattern, html)
        if caption_match:
            caption = caption_match.group(1).replace('\\n', '\n').replace('\\/', '/')
        
        logger.info(f"Total media items: {len(media_items)}")
        
        if media_items:
            return {
                "success": True,
                "data": {
                    "caption": caption,
                    "mediaItems": media_items
                }
            }
        
        return None
        
    except Exception as e:
        logger.exception(f"Error in download_from_embed: {str(e)}")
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

if __name__ == '__main__':
    import os
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port)
