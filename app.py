from flask import Flask, request, jsonify
from flask_cors import CORS
import requests
import re
import json

app = Flask(__name__)
CORS(app)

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
        
        # Method 1: Try embed endpoint
        result = download_from_embed(shortcode)
        
        if result:
            return jsonify(result)
        
        return jsonify({
            "success": False,
            "error": "Could not fetch media"
        }), 500
        
    except Exception as e:
        return jsonify({
            "success": False,
            "error": str(e)
        }), 500

def download_from_embed(shortcode):
    try:
        embed_url = f"https://www.instagram.com/p/{shortcode}/embed/captioned/"
        
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
        }
        
        response = requests.get(embed_url, headers=headers, timeout=30)
        html = response.text
        
        media_items = []
        caption = ""
        
        # Extract video URLs
        video_pattern = r'"video_url":"([^"]+)"'
        videos = re.findall(video_pattern, html)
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
        
        # Check for carousel
        carousel_pattern = r'"edge_sidecar_to_children".*?"edges":\[(.*?)\]'
        carousel_match = re.search(carousel_pattern, html, re.DOTALL)
        
        if carousel_match:
            edges = carousel_match.group(1)
            
            # Extract all videos from carousel
            carousel_videos = re.findall(r'"video_url":"([^"]+)"', edges)
            for video in carousel_videos:
                video_url = video.replace('\\/', '/')
                if not any(item['url'] == video_url for item in media_items):
                    media_items.append({
                        "type": "video",
                        "url": video_url,
                        "thumbnailUrl": None
                    })
            
            # Extract all images from carousel
            carousel_images = re.findall(r'"display_url":"([^"]+)"', edges)
            seen_carousel = set()
            for image in carousel_images:
                image_url = image.replace('\\/', '/')
                if ('cdninstagram' in image_url or 'fbcdn' in image_url) and image_url not in seen_carousel:
                    seen_carousel.add(image_url)
                    if not any(item['url'] == image_url for item in media_items):
                        media_items.append({
                            "type": "image",
                            "url": image_url,
                            "thumbnailUrl": None
                        })
        
        # Remove duplicates
        unique_media = []
        seen_urls = set()
        for item in media_items:
            if item['url'] not in seen_urls:
                seen_urls.add(item['url'])
                unique_media.append(item)
        
        if unique_media:
            return {
                "success": True,
                "data": {
                    "caption": caption,
                    "mediaItems": unique_media
                }
            }
        
        return None
        
    except Exception as e:
        print(f"Error in download_from_embed: {e}")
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
