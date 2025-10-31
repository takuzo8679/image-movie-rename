import os
import shutil
import subprocess
from datetime import datetime, timezone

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
            'SubSecDateTimeOriginal',
            'DateTimeOriginal',
            'SubSecCreateDate',
            'CreateDate'
        ]
        # .%f (ミリ秒) と %z (タイムゾーン) を両方同時にパースするのはstrptimeの挙動が不安定な場合があるため、
        # まずはタイムゾーンを優先し、秒までの精度で試行する。
        for tag in tags_to_try:
            cmd = ["exiftool", f"-{tag}", "-s3", "-d", "%Y-%m-%d %H:%M:%S%z", file_path]
            result = subprocess.run(cmd, capture_output=True, text=True, check=False)
            
            if result.returncode == 0 and result.stdout.strip():
                datestr = sanitize_datestr(result.stdout.strip())
                if datestr:
                    try:
                        # タイムゾーン付きでパース
                        return datetime.strptime(datestr, '%Y-%m-%d %H:%M:%S%z')
                    except ValueError:
                        try:
                            # タイムゾーンなし（ナイーブな日時）としてパース
                            return datetime.strptime(datestr, '%Y-%m-%d %H:%M:%S')
                        except ValueError:
                            continue

        # FileModifyDateをフォールバックとして使用
        cmd = ["exiftool", "-FileModifyDate", "-s3", "-d", "%Y-%m-%d %H:%M:%S%z", file_path]
        result = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if result.returncode == 0 and result.stdout.strip():
            datestr = sanitize_datestr(result.stdout.strip())
            if datestr:
                try:
                    return datetime.strptime(datestr, '%Y-%m-%d %H:%M:%S%z')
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

def get_datetime_from_filename(filename):
    """特定のフォーマットのファイル名から日時を解析する"""
    # Google Pixel形式: PXL_YYYYMMDD_HHMMSSmmm.mp4 (UTC)
    if filename.startswith('PXL_'):
        try:
            base = os.path.splitext(filename)[0]
            parts = base.split('_')
            if len(parts) >= 3:
                datetime_str = parts[1] + parts[2]
                dt_str_main = datetime_str[:14]
                milliseconds = int(datetime_str[14:17]) # ミリ秒は3桁
                utc_dt = datetime.strptime(dt_str_main, '%Y%m%d%H%M%S').replace(
                    microsecond=milliseconds * 1000,
                    tzinfo=timezone.utc
                )
                return utc_dt.astimezone(None)
        except (IndexError, ValueError):
            pass # 解析失敗時は次の形式へ

    # 一般的な形式: YYYY-MM-DD_HH-MM-SS_mmm.ext (Local Time)
    # HEIC/HEIF/MOV/JPEGファイルなど、ファイル名の信頼性が高い場合に限定
    if filename.lower().endswith(('.heic', '.heif', '.mov', '.jpg', '.jpeg')):
        try:
            base = os.path.splitext(filename)[0]
            parts = base.split('_')
            if len(parts) == 3:
                date_part, time_part, ms_part = parts
                # 形式をより厳密にチェック
                datetime.strptime(date_part, '%Y-%m-%d')
                datetime.strptime(time_part, '%H-%M-%S') # ハイフン形式の時刻を検証
                if not ms_part.isdigit():
                    raise ValueError("Millisecond part is not a digit.")

                # strptime用にハイフンをコロンに置換
                time_part_fixed = time_part.replace('-', ':')
                dt_str = f"{date_part} {time_part_fixed}"
                milliseconds = int(ms_part)
                return datetime.strptime(dt_str, '%Y-%m-%d %H:%M:%S').replace(microsecond=milliseconds * 1000)
        except (IndexError, ValueError):
            pass # 解析失敗時はNoneを返す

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

        # 優先順位1: ファイル名から日時を取得
        creation_time = get_datetime_from_filename(filename)

        # 優先順位2: exiftoolでメタデータから日時を取得
        if not creation_time:
            creation_time = get_exiftool_datetime(in_path)

        # 優先順位3: Pillowでメタデータから日時を取得
        if not creation_time:
            creation_time = get_pillow_datetime(in_path)
        
        # 優先順位4: ファイルの最終更新日時を取得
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
        base_new_filename = creation_time.strftime("%Y-%m-%d_%H-%M-%S") + f"_{milliseconds}"
        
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