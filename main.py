

import os
import shutil
import subprocess
from datetime import datetime

try:
    from PIL import Image
    from PIL.ExifTags import TAGS
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False

def sanitize_datestr(datestr):
    """exiftoolが返す可能性のある不正な日付文字列を修正する"""
    if not datestr or datestr == '-':
        return None
    sanitized = datestr.replace('..', '.')
    if sanitized.endswith('.'):
        sanitized = sanitized[:-1]
    return sanitized

def get_exiftool_datetime(file_path):
    """exiftoolを使って撮影日時を取得する"""
    try:
        tags_to_try = [
            'SubSecCreateDate',
            'SubSecDateTimeOriginal',
            'CreateDate',
            'DateTimeOriginal'
        ]
        for tag in tags_to_try:
            cmd = ["exiftool", f"-{tag}", "-s3", "-d", "%Y-%m-%d %H:%M:%S.%f", file_path]
            result = subprocess.run(cmd, capture_output=True, text=True, check=False)
            
            if result.returncode == 0 and result.stdout.strip():
                datestr = sanitize_datestr(result.stdout.strip())
                if datestr:
                    try:
                        return datetime.strptime(datestr, '%Y-%m-%d %H:%M:%S.%f')
                    except ValueError:
                        try:
                            return datetime.strptime(datestr, '%Y-%m-%d %H:%M:%S')
                        except ValueError:
                            continue

        cmd = ["exiftool", "-FileModifyDate", "-s3", "-d", "%Y-%m-%d %H:%M:%S.%f", file_path]
        result = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if result.returncode == 0 and result.stdout.strip():
            datestr = sanitize_datestr(result.stdout.strip())
            if datestr:
                try:
                    return datetime.strptime(datestr, '%Y-%m-%d %H:%M:%S.%f')
                except ValueError:
                    try:
                        return datetime.strptime(datestr, '%Y-%m-%d %H:%M:%S')
                    except ValueError:
                        pass

    except (FileNotFoundError, subprocess.CalledProcessError):
        return None
    return None

def get_pillow_datetime(image_path):
    """Pillowを使ってEXIFから撮影日時を取得する"""
    if not PIL_AVAILABLE:
        return None
    
    try:
        with Image.open(image_path) as img:
            if img.format.upper() in ["HEIC", "HEIF"]:
                try:
                    import pillow_heif
                    pillow_heif.register_heif_opener()
                    img = Image.open(image_path)
                except ImportError:
                    return None

            exif_data = img._getexif()
            if exif_data is not None:
                if 36867 in exif_data: # DateTimeOriginal
                    return datetime.strptime(exif_data[36867], '%Y:%m:%d %H:%M:%S')
                if 306 in exif_data: # DateTime
                    return datetime.strptime(exif_data[306], '%Y:%m:%d %H:%M:%S')
    except Exception:
        return None
    return None

def main():
    """メイン処理"""
    in_dir = "in"
    out_dir = "out"

    # スクリプト実行前にoutフォルダをクリーンアップ
    if os.path.exists(out_dir):
        shutil.rmtree(out_dir)
        print(f"Cleaned up directory: {out_dir}")
    os.makedirs(out_dir)
    print(f"Created directory: {out_dir}")

    # --- ファイル処理 ---
    for filename in sorted(os.listdir(in_dir)):
        in_path = os.path.join(in_dir, filename)

        if not os.path.isfile(in_path) or filename.startswith('.'):
            continue

        creation_time = None
        
        creation_time = get_exiftool_datetime(in_path)

        if not creation_time:
            creation_time = get_pillow_datetime(in_path)
        
        if not creation_time:
            try:
                mtime = os.path.getmtime(in_path)
                creation_time = datetime.fromtimestamp(mtime)
            except Exception as e:
                print(f"Warning: Could not get any date for {filename}: {e}")
                continue
        
        if not creation_time:
            print(f"Warning: Skipping {filename} as no timestamp could be determined.")
            continue

        _, extension = os.path.splitext(filename)
        milliseconds = f"{creation_time.microsecond // 1000:03d}"
        base_new_filename = creation_time.strftime("%Y%m%d%H%M%S") + milliseconds
        
        new_filename = base_new_filename + extension
        out_path = os.path.join(out_dir, new_filename)
        
        counter = 1
        while os.path.exists(out_path):
            new_filename = f"{base_new_filename}_{counter}{extension}"
            out_path = os.path.join(out_dir, new_filename)
            counter += 1

        try:
            shutil.copy2(in_path, out_path)
            # print(f"Copied: {filename} -> {new_filename}") # ログが多すぎるのでコメントアウト
        except Exception as e:
            print(f"Error: Could not copy {filename}: {e}")

    print("\nFile processing complete.")

    # --- 検証処理 ---
    in_files = {f for f in os.listdir(in_dir) if os.path.isfile(os.path.join(in_dir, f)) and not f.startswith('.')}
    out_files = {f for f in os.listdir(out_dir) if os.path.isfile(os.path.join(out_dir, f)) and not f.startswith('.')}
    
    print("\n--- Verification Result ---")
    print(f"Source files in '{in_dir}': {len(in_files)}")
    print(f"Copied files in '{out_dir}': {len(out_files)}")

    if len(in_files) == len(out_files):
        print("\nSuccess! The number of files in 'in' and 'out' directories match.")
    else:
        print(f"\nError: File count mismatch. {len(in_files) - len(out_files)} files are missing.")

if __name__ == "__main__":
    main()
