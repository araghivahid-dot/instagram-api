from flask import Flask, request, jsonify
from flask_cors import CORS
import requests
import re
import json
import logging

app = Flask(__name__)
CORS(app)

logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger(__name__)

@app.route('/')
def home():
    return jsonify({
        "status": "ok",
        "message": "Instagram Downloader API is running",
        "version": "3.0.0"
    })

@app.route('/download', methods=['POST'])
def download():
    try:
        logger.info("Download request received")
        
        data = request.get_json()
        post_url = data.get('url')
        
        logger.info(f"URL received: {post_url}")
        
        if not post_url:
            return jsonify({
                "success": False,
                "error": "URL is required"
            }), 400
        
        shortcode = extract_shortcode(post_url)
        logger.info(f"Shortcode extracted: {shortcode}")
        
        if not shortcode:
            return jsonify({
                "success": False,
                "error": "Invalid Instagram URL"
            }), 400
        
        # Try different methods
        result = try_oembed(shortcode)
        if not result:
            result = try_embed_json(shortcode)
        if not result:
            result = try_embed_html(shortcode)
        
        if result:
            logger.info("Download successful")
            return jsonify(result)
        
        logger.error("All methods failed")
        return jsonify({
            "success": False,
            "error": "Could not fetch media from Instagram"
        }), 500
        
    except Exception as e:
        logger.exception(f"Error in download: {str(e)}")
        return jsonify({
            "success": False,
            "error": str(e)
        }), 500

def try_oembed(shortcode):
    """Try Instagram oEmbed API"""
    try:
        oembed_url = f"https://www.instagram.com/p/{shortcode}/"
        api_url = f"https://graph.facebook.com/v12.0/instagram_oembed?url={oembed_url}&access_token=YOUR_TOKEN"
        
        # This won't work without token, but trying anyway
        logger.info("Trying oEmbed method")
        return None
        
    except Exception as e:
        logger.error(f"oEmbed failed: {e}")
        return None

def try_embed_json(shortcode):
    """Try to extract JSON from embed page"""
    try:
        embed_url = f"https://www.instagram.com/p/{shortcode}/embed/captioned/"
        logger.info(f"Trying embed JSON: {embed_url}")
        
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
        }
        
        response = requests.get(embed_url, headers=headers, timeout=30)
        html = response.text
        
        # Look for window.__additionalDataLoaded
        json_pattern = r'window\.__additionalDataLoaded\([^,]+,(\{.+?\})\);'
        matches = re.findall(json_pattern, html, re.DOTALL)
        
        for match in matches:
            try:
                data = json.loads(match)
                logger.info(f"Found JSON data: {len(str(data))} chars")
                
                # Navigate through the JSON structure
                media_items = []
                caption = ""
                
                # Try to find media in different possible structures
                if 'graphql' in data:
                    shortcode_media = data.get('graphql', {}).get('shortcode_media', {})
                elif 'data' in data:
                    shortcode_media = data.get('data', {})
                else:
                    shortcode_media = data
                
                # Extract caption
                edge_caption = shortcode_media.get('edge_media_to_caption', {})
                edges = edge_caption.get('edges', [])
                if edges and len(edges) > 0:
                    caption = edges[0].get('node', {}).get('text', '')
                
                # Check if it's a carousel
                typename = shortcode_media.get('__typename', '')
                
                if typename == 'GraphSidecar':
                    # Carousel
                    sidecar_edges = shortcode_media.get('edge_sidecar_to_children', {}).get('edges', [])
                    for edge in sidecar_edges:
                        node = edge.get('node', {})
                        if node.get('is_video'):
                            media_items.append({
                                "type": "video",
                                "url": node.get('video_url', ''),
                                "thumbnailUrl": node.get('display_url', '')
                            })
                        else:
                            media_items.append({
                                "type": "image",
                                "url": node.get('display_url', ''),
                                "thumbnailUrl": None
                            })
                else:
                    # Single media
                    if shortcode_media.get('is_video'):
                        media_items.append({
                            "type": "video",
                            "url": shortcode_media.get('video_url', ''),
                            "thumbnailUrl": shortcode_media.get('display_url', '')
                        })
                    else:
                        media_items.append({
                            "type": "image",
                            "url": shortcode_media.get('display_url', ''),
                            "thumbnailUrl": None
                        })
                
                if media_items:
                    logger.info(f"Extracted {len(media_items)} media items")
                    return {
                        "success": True,
                        "data": {
                            "caption": caption,
                            "mediaItems": media_items
                        }
                    }
                    
            except json.JSONDecodeError as je:
                logger.error(f"JSON decode error: {je}")
                continue
        
        return None
        
    except Exception as e:
        logger.exception(f"Embed JSON failed: {e}")
        return None

def try_embed_html(shortcode):
    """Try to extract from HTML with multiple patterns"""
    try:
        embed_url = f"https://www.instagram.com/p/{shortcode}/embed/"
        logger.info(f"Trying embed HTML: {embed_url}")
        
        headers = {
            'User-Agent': 'Mozilla/5.0 (iPhone; CPU iPhone OS 14_0 like Mac OS X) AppleWebKit/605.1.15',
        }
        
        response = requests.get(embed_url, headers=headers, timeout=30)
        html = response.text
        
        # Try to find any image or video URLs
        media_items = []
        
        # Look for any high-quality image URLs
        url_patterns = [
            r'https://[^"\']+\.cdninstagram\.com/[^"\']+',
            r'https://[^"\']+\.fbcdn\.net/[^"\']+',
        ]
        
        all_urls = set()
        for pattern in url_patterns:
            urls = re.findall(pattern, html)
            all_urls.update(urls)
        
        logger.info(f"Found {len(all_urls)} potential URLs")
        
        # Filter for actual media
        for url in all_urls:
            if any(x in url for x in ['.jpg', '.jpeg', '.png', '.mp4']):
                if '.mp4' in url:
                    media_items.append({
                        "type": "video",
                        "url": url,
                        "thumbnailUrl": None
                    })
                else:
                    # Only keep high-res images
                    if any(x in url for x in ['1080x1080', '1440x1440', '1080x', 's1080x']):
                        media_items.append({
                            "type": "image",
                            "url": url,
                            "thumbnailUrl": None
                        })
        
        # Remove duplicates
        unique_items = []
        seen = set()
        for item in media_items:
            if item['url'] not in seen:
                seen.add(item['url'])
                unique_items.append(item)
        
        if unique_items:
            logger.info(f"Found {len(unique_items)} media items from HTML")
            return {
                "success": True,
                "data": {
                    "caption": "",
                    "mediaItems": unique_items
                }
            }
        
        return None
        
    except Exception as e:
        logger.exception(f"Embed HTML failed: {e}")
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
