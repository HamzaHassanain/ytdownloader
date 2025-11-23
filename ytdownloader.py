#!/usr/bin/env python3
"""
YouTube Downloader - Enhanced version with better error handling and progress tracking
"""

import os
import sys
import argparse
from pathlib import Path
from typing import Optional, List
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
import threading

try:
    from yt_dlp import YoutubeDL
    from yt_dlp.utils import DownloadError
except ImportError:
    print("Error: yt-dlp is not installed. Install it with: pip install yt-dlp")
    sys.exit(1)

try:
    from mutagen.mp4 import MP4, MP4Cover
    from mutagen.id3 import ID3, APIC, TIT2, TPE1, TALB, TDRC, TRCK, TCON
    from mutagen.mp3 import MP3
except ImportError:
    print("Error: mutagen is not installed. Install it with: pip install mutagen")
    sys.exit(1)


class YouTubeDownloader:
    """Main class for handling YouTube downloads with metadata"""

    def __init__(self, output_dir: str = "./downloads", quality: str = "best", max_workers: int = 3):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.quality = quality
        self.max_workers = max_workers
        self.current_file = None
        self.lock = threading.Lock()
        self._check_ffmpeg()

    def _check_ffmpeg(self):
        """Check if FFmpeg is installed"""
        try:
            subprocess.run(['ffmpeg', '-version'],
                           capture_output=True, check=True)
            print("✅ FFmpeg is installed")
        except (subprocess.CalledProcessError, FileNotFoundError):
            print("⚠️  WARNING: FFmpeg not found! Audio conversion may fail.")
            print("   Install with: sudo apt install ffmpeg")
            response = input("Continue anyway? (y/n): ")
            if response.lower() != 'y':
                sys.exit(1)

    def get_base_options(self) -> dict:
        """Get base yt-dlp options"""
        return {
            'quiet': False,
            'no_warnings': False,
            'extract_flat': False,
            'ignoreerrors': False,  # Changed to False to see errors
            'writethumbnail': True,
            'geo_bypass': True,
            'extractor_args': {'youtube': {'player_client': ['android', 'web']}},
            'nocheckcertificate': True,
            'progress_hooks': [self._progress_hook],
            'noprogress': False,
        }

    def _progress_hook(self, d):
        """Progress hook for download updates"""
        if d['status'] == 'downloading':
            if 'filename' in d:
                self.current_file = Path(d['filename']).name
            if '_percent_str' in d:
                with self.lock:
                    print(f"\r⬇️  {self.current_file}: {d['_percent_str']} at {
                          d.get('_speed_str', 'N/A')}", end='', flush=True)
        elif d['status'] == 'finished':
            if 'filename' in d:
                filename = Path(d['filename']).name
                with self.lock:
                    print(f"\r✅ Finished: {
                          filename}                              ")
        elif d['status'] == 'error':
            with self.lock:
                print(f"\r❌ Download error!                    ")

    def download_video(self, url: str, format_type: str = "video") -> bool:
        """
        Download a single video

        Args:
            url: YouTube video URL
            format_type: 'video' or 'audio'
        """
        ydl_opts = self.get_base_options()

        if format_type == "audio":
            ydl_opts.update({
                'format': 'bestaudio/best',
                'postprocessors': [
                    {
                        'key': 'FFmpegExtractAudio',
                        'preferredcodec': 'mp3',
                        'preferredquality': '320',
                    },
                    {
                        'key': 'FFmpegMetadata',
                        'add_metadata': True,
                    },
                    {
                        'key': 'EmbedThumbnail',
                        'already_have_thumbnail': False,
                    },
                ],
                'outtmpl': str(self.output_dir / '%(title)s.%(ext)s'),
                'keepvideo': False,
            })
        else:
            ydl_opts.update({
                'format': f'bestvideo[height<={self.quality}]+bestaudio/best' if self.quality != 'best' else 'bestvideo+bestaudio/best',
                'merge_output_format': 'mp4',
                'postprocessors': [
                    {
                        'key': 'FFmpegMetadata',
                        'add_metadata': True,
                    },
                    {
                        'key': 'EmbedThumbnail',
                        'already_have_thumbnail': False,
                    },
                ],
                'outtmpl': str(self.output_dir / '%(title)s.%(ext)s'),
            })

        try:
            with YoutubeDL(ydl_opts) as ydl:
                print(f"\n📥 Downloading: {url}")
                info = ydl.extract_info(url, download=True)

                if info:
                    self._display_metadata(info)
                    return True

        except DownloadError as e:
            print(f"❌ Error downloading {url}: {e}")
            return False
        except Exception as e:
            print(f"❌ Unexpected error: {e}")
            import traceback
            traceback.print_exc()
            return False

        return False

    def _download_single_video_from_playlist(self, video_data: dict, index: int, total: int, format_type: str) -> tuple:
        """
        Download a single video from playlist (for parallel execution)

        Returns:
            tuple: (success: bool, video_id: str, title: str, error: str or None)
        """
        video_id = video_data['id']
        title = video_data.get('title', 'Unknown')[:60]

        try:
            with self.lock:
                print(f"\n[{index}/{total}] 📥 {title}")

            # Create new ydl instance for this thread
            ydl_opts = self.get_base_options()
            ydl_opts['ignoreerrors'] = True

            if format_type == "audio":
                ydl_opts.update({
                    'format': 'bestaudio/best',
                    'postprocessors': [
                        {
                            'key': 'FFmpegExtractAudio',
                            'preferredcodec': 'mp3',
                            'preferredquality': '320',
                        },
                        {
                            'key': 'FFmpegMetadata',
                            'add_metadata': True,
                        },
                        {
                            'key': 'EmbedThumbnail',
                            'already_have_thumbnail': False,
                        },
                    ],
                    'outtmpl': str(self.output_dir / '%(playlist_title)s/%(playlist_index)s - %(title)s.%(ext)s'),
                    'keepvideo': False,
                })
            else:
                ydl_opts.update({
                    'format': f'bestvideo[height<={self.quality}]+bestaudio/best' if self.quality != 'best' else 'bestvideo+bestaudio/best',
                    'merge_output_format': 'mp4',
                    'postprocessors': [
                        {
                            'key': 'FFmpegMetadata',
                            'add_metadata': True,
                        },
                        {
                            'key': 'EmbedThumbnail',
                            'already_have_thumbnail': False,
                        },
                    ],
                    'outtmpl': str(self.output_dir / '%(playlist_title)s/%(playlist_index)s - %(title)s.%(ext)s'),
                })

            video_url = f"https://www.youtube.com/watch?v={video_id}"

            with YoutubeDL(ydl_opts) as ydl:
                result = ydl.extract_info(video_url, download=True)

                if result:
                    with self.lock:
                        print(f"✅ [{index}/{total}] Success: {title}")
                    return (True, video_id, title, None)
                else:
                    with self.lock:
                        print(f"⚠️  [{index}/{total}] Skipped: {title}")
                    return (False, video_id, title, "Skipped")

        except Exception as e:
            error_msg = str(e)[:100]
            with self.lock:
                print(f"❌ [{index}/{total}] Failed: {title} - {error_msg}")
            return (False, video_id, title, error_msg)

    def download_playlist(self, url: str, format_type: str = "video",
                          start: Optional[int] = None, end: Optional[int] = None,
                          parallel: bool = True) -> dict:
        """
        Download a playlist

        Args:
            url: YouTube playlist URL
            format_type: 'video' or 'audio'
            start: Start index (1-based)
            end: End index (1-based)
            parallel: Enable parallel downloads (default: True)

        Returns:
            dict with download statistics
        """
        ydl_opts = self.get_base_options()
        ydl_opts['ignoreerrors'] = True  # Continue on errors for playlists

        # Playlist-specific options
        if start or end:
            ydl_opts['playlist_items'] = f"{start or 1}-{end or ''}"

        stats = {'successful': 0, 'failed': 0, 'total': 0, 'skipped': 0}

        try:
            with YoutubeDL(ydl_opts) as ydl:
                print(f"\n📑 Processing playlist: {url}")

                # Extract playlist info first
                print("📊 Extracting playlist information...")
                playlist_info = ydl.extract_info(url, download=False)

                if playlist_info and 'entries' in playlist_info:
                    entries = [e for e in playlist_info['entries'] if e]

                    # Apply range filter
                    if start or end:
                        start_idx = (start - 1) if start else 0
                        end_idx = end if end else len(entries)
                        entries = entries[start_idx:end_idx]

                    stats['total'] = len(entries)
                    print(f"📊 Playlist: {
                          playlist_info.get('title', 'Unknown')}")
                    print(f"📊 Videos to download: {stats['total']}")
                    print(
                        f"🔧 Mode: {'Parallel' if parallel else 'Sequential'}")
                    if parallel:
                        print(f"🔧 Workers: {self.max_workers}")
                    print(f"{'─' * 60}\n")

                    if parallel and self.max_workers > 1:
                        # Parallel download using ThreadPoolExecutor
                        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
                            futures = []
                            for i, entry in enumerate(entries, 1):
                                future = executor.submit(
                                    self._download_single_video_from_playlist,
                                    entry, i, stats['total'], format_type
                                )
                                futures.append(future)

                            # Process completed downloads
                            for future in as_completed(futures):
                                try:
                                    success, video_id, title, error = future.result()
                                    if success:
                                        stats['successful'] += 1
                                    elif error == "Skipped":
                                        stats['skipped'] += 1
                                    else:
                                        stats['failed'] += 1
                                except Exception as e:
                                    stats['failed'] += 1
                                    print(f"❌ Task failed: {e}")
                    else:
                        # Sequential download (original method)
                        for i, entry in enumerate(entries, 1):
                            success, video_id, title, error = self._download_single_video_from_playlist(
                                entry, i, stats['total'], format_type
                            )
                            if success:
                                stats['successful'] += 1
                            elif error == "Skipped":
                                stats['skipped'] += 1
                            else:
                                stats['failed'] += 1

        except Exception as e:
            print(f"❌ Error processing playlist: {e}")
            import traceback
            traceback.print_exc()
            stats['failed'] = stats['total'] - stats['successful']

        return stats

    def get_metadata(self, url: str) -> Optional[dict]:
        """
        Extract metadata without downloading

        Args:
            url: YouTube video/playlist URL

        Returns:
            dict containing metadata
        """
        ydl_opts = {
            'quiet': True,
            'no_warnings': True,
            'extract_flat': 'in_playlist',
            'extractor_args': {'youtube': {'player_client': ['android', 'web']}},
        }

        try:
            with YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=False)
                return info
        except Exception as e:
            print(f"❌ Error extracting metadata: {e}")
            return None

    def _display_metadata(self, info: dict):
        """Display formatted metadata"""
        print(f"\n{'═' * 60}")
        print(f"📝 Metadata Information")
        print(f"{'═' * 60}")
        print(f"🎬 Title: {info.get('title', 'N/A')}")
        print(f"👤 Uploader: {info.get('uploader', 'N/A')}")
        print(f"📅 Upload Date: {info.get('upload_date', 'N/A')}")
        print(f"⏱️  Duration: {
              self._format_duration(info.get('duration', 0))}")
        print(f"👁️  Views: {info.get('view_count', 'N/A'):,}")
        print(f"👍 Likes: {info.get('like_count', 'N/A')}")
        print(f"📝 Description: {info.get('description', 'N/A')[:100]}...")

        if info.get('tags'):
            print(f"🏷️  Tags: {', '.join(info.get('tags', [])[:5])}")

        if info.get('categories'):
            print(f"📂 Category: {', '.join(info.get('categories', []))}")

        print(f"{'═' * 60}\n")

    @staticmethod
    def _format_duration(seconds: int) -> str:
        """Format duration in seconds to HH:MM:SS"""
        if not seconds:
            return "N/A"
        hours = seconds // 3600
        minutes = (seconds % 3600) // 60
        secs = seconds % 60

        if hours > 0:
            return f"{hours:02d}:{minutes:02d}:{secs:02d}"
        return f"{minutes:02d}:{secs:02d}"


def main():
    """Main CLI entry point"""
    parser = argparse.ArgumentParser(
        description="YouTube Downloader - Download videos/audio from YouTube with full metadata",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Download a video
  %(prog)s -u "https://youtube.com/watch?v=VIDEO_ID"
  
  # Download as MP3 with metadata
  %(prog)s -u "https://youtube.com/watch?v=VIDEO_ID" -a
  
  # Download a playlist as MP3
  %(prog)s -u "https://youtube.com/playlist?list=PLAYLIST_ID" -a -p
  
  # Download playlist items 1-10
  %(prog)s -u "PLAYLIST_URL" -p --start 1 --end 10
  
  # Get metadata only
  %(prog)s -u "VIDEO_URL" -m
  
  # Download with custom output directory
  %(prog)s -u "VIDEO_URL" -o /path/to/output -a
  
  # Download best quality video
  %(prog)s -u "VIDEO_URL" -q best
        """
    )

    parser.add_argument(
        '-u', '--url',
        required=True,
        help='YouTube video or playlist URL'
    )

    parser.add_argument(
        '-o', '--output',
        default='./downloads',
        help='Output directory (default: ./downloads)'
    )

    parser.add_argument(
        '-a', '--audio',
        action='store_true',
        help='Download as audio only (MP3)'
    )

    parser.add_argument(
        '-p', '--playlist',
        action='store_true',
        help='Download entire playlist'
    )

    parser.add_argument(
        '-q', '--quality',
        default='best',
        choices=['best', '2160', '1440', '1080', '720', '480', '360'],
        help='Video quality (default: best)'
    )

    parser.add_argument(
        '--start',
        type=int,
        help='Start index for playlist (1-based)'
    )

    parser.add_argument(
        '--end',
        type=int,
        help='End index for playlist (1-based)'
    )

    parser.add_argument(
        '-m', '--metadata',
        action='store_true',
        help='Display metadata only (no download)'
    )

    parser.add_argument(
        '-v', '--verbose',
        action='store_true',
        help='Verbose output'
    )

    parser.add_argument(
        '-w', '--workers',
        type=int,
        default=3,
        help='Number of parallel downloads (default: 3, use 1 for sequential)'
    )

    parser.add_argument(
        '--no-parallel',
        action='store_true',
        help='Disable parallel downloads (download sequentially)'
    )

    parser.add_argument(
        '--version',
        action='version',
        version='%(prog)s 1.2.0'
    )

    args = parser.parse_args()

    # Print banner
    print("""
╔═══════════════════════════════════════════════════════════╗
║           YouTube Downloader v1.2.0                       ║
║     Download Videos/Audio with Full Metadata Support     ║
║              🚀 Now with Parallel Downloads! 🚀            ║
╚═══════════════════════════════════════════════════════════╝
    """)

    # Initialize downloader
    downloader = YouTubeDownloader(
        output_dir=args.output,
        quality=args.quality,
        max_workers=args.workers
    )

    # Metadata only mode
    if args.metadata:
        print("📊 Fetching metadata...")
        metadata = downloader.get_metadata(args.url)
        if metadata:
            downloader._display_metadata(metadata)

            if metadata.get('entries'):
                print(f"\n📑 Playlist contains {
                      len(metadata['entries'])} videos")
                for i, entry in enumerate(metadata['entries'][:10], 1):
                    if entry:
                        print(f"  {i}. {entry.get('title', 'N/A')}")
                if len(metadata['entries']) > 10:
                    print(f"  ... and {len(metadata['entries']) - 10} more")
        return

    # Download mode
    format_type = "audio" if args.audio else "video"
    format_label = "🎵 MP3" if args.audio else "🎬 Video"

    print(f"📁 Output directory: {args.output}")
    print(f"🎯 Format: {format_label}")

    if args.playlist:
        print(f"📑 Mode: Playlist Download")
        if args.start or args.end:
            print(f"🔢 Range: {args.start or 1} to {args.end or 'end'}")

        stats = downloader.download_playlist(
            args.url,
            format_type=format_type,
            start=args.start,
            end=args.end,
            parallel=not args.no_parallel
        )

        print(f"\n{'═' * 60}")
        print(f"📊 Download Statistics")
        print(f"{'═' * 60}")
        print(f"✅ Successful: {stats['successful']}")
        print(f"❌ Failed: {stats['failed']}")
        print(f"⚠️  Skipped: {stats['skipped']}")
        print(f"📊 Total: {stats['total']}")
        print(f"{'═' * 60}\n")

        # List downloaded files
        if stats['successful'] > 0:
            print(f"📁 Downloaded files in: {args.output}")
            try:
                output_path = Path(args.output)
                files = []
                for ext in ['*.mp3', '*.mp4', '*.webm', '*.m4a']:
                    files.extend(output_path.rglob(ext))

                if files:
                    print(f"{'─' * 60}")
                    # Show last 15
                    for i, file in enumerate(sorted(files)[-15:], 1):
                        size_mb = file.stat().st_size / (1024 * 1024)
                        rel_path = file.relative_to(output_path)
                        print(f"{i}. {rel_path} ({size_mb:.1f} MB)")
                    if len(files) > 15:
                        print(f"... and {len(files) - 15} more files")
                    print(f"{'─' * 60}")
                    print(f"\n📊 Total: {len(files)} files")
                else:
                    print("⚠️  No audio/video files found. Check for errors above.")
                    print("💡 Tip: Make sure FFmpeg is installed")
            except Exception as e:
                print(f"⚠️  Could not list files: {e}")

    else:
        print(f"🎯 Mode: Single Download")
        success = downloader.download_video(args.url, format_type=format_type)

        if success:
            print(f"\n✅ Download completed successfully!")

            # Show downloaded file
            try:
                output_path = Path(args.output)
                files = []
                for ext in ['*.mp3', '*.mp4', '*.webm', '*.m4a']:
                    files.extend(output_path.glob(ext))

                if files:
                    latest_file = max(files, key=lambda f: f.stat().st_mtime)
                    size_mb = latest_file.stat().st_size / (1024 * 1024)
                    print(f"📄 File: {latest_file.name} ({size_mb:.1f} MB)")
            except:
                pass
        else:
            print(f"\n❌ Download failed!")
            sys.exit(1)

    print(f"\n🎉 All operations completed!")
    print(f"📁 Files saved to: {args.output}\n")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n⚠️  Download interrupted by user.")
        sys.exit(0)
    except Exception as e:
        print(f"\n❌ Fatal error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
