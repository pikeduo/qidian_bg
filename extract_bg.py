import os
import json
import requests
import zipfile
import tempfile
import shutil
import re

# ================= 配置区域 =================
# 存放 JSON 文件的目录路径 (当前目录下的 JSON 文件夹)
JSON_DIR = "JSON"
# 输出图片的主目录
BASE_IMG_DIR = "img"
# 用于记录已处理 MD5 的本地文件路径
MD5_RECORD_FILE = "processed_md5.txt"

# 定义 JSON 文件与目标文件夹的映射关系
CATEGORY_MAPPING = {
    "101.json": "免费背景",
    "102.json": "会员卡专属",
    "103.json": "活动限定"
}


# ============================================

def sanitize_filename(name):
    """过滤文件名中的非法字符，防止保存失败"""
    return re.sub(r'[\\/*?:"<>|]', "", name).strip()


def load_processed_md5():
    """从本地文件加载已处理的 MD5 记录"""
    processed = set()
    if os.path.exists(MD5_RECORD_FILE):
        with open(MD5_RECORD_FILE, 'r', encoding='utf-8') as f:
            for line in f:
                processed.add(line.strip())
    return processed


def record_md5(md5):
    """将成功处理的 MD5 追加写入到本地文件"""
    with open(MD5_RECORD_FILE, 'a', encoding='utf-8') as f:
        f.write(f"{md5}\n")


def find_background(zip_ref):
    """从压缩包中定位阅读底图，兼容主题配置指定的文件名。"""
    files = {
        info.filename: info
        for info in zip_ref.infolist()
        if not info.is_dir() and "__MACOSX" not in info.filename.split("/")
    }
    for path, info in files.items():
        if os.path.splitext(path.rsplit("/", 1)[-1])[0] == "readBg":
            return info

    for path, info in files.items():
        folder, _, filename = path.rpartition("/")
        if filename != "theme.json":
            continue
        try:
            config = json.loads(zip_ref.read(info))
        except (json.JSONDecodeError, UnicodeDecodeError):
            continue

        # 部分主题通过 bg.image 引用非标准命名的底图，例如 11readBg.jpg。
        background = config.get("bg") if isinstance(config, dict) else None
        image = background.get("image") if isinstance(background, dict) else None
        if isinstance(image, str) and image:
            image_path = f"{folder}/{image}" if folder else image
            if image_path in files:
                return files[image_path]
    return None


def process_themes():
    """按主题分类增量提取阅读底图，并记录成功处理的 MD5。"""
    processed_md5 = load_processed_md5()
    print(f"[*] 成功加载本地记录，发现 {len(processed_md5)} 条已处理数据。")

    os.makedirs(BASE_IMG_DIR, exist_ok=True)

    for json_filename, folder_name in CATEGORY_MAPPING.items():
        target_folder = os.path.join(BASE_IMG_DIR, folder_name)
        os.makedirs(target_folder, exist_ok=True)

        json_path = os.path.join(JSON_DIR, json_filename)
        if not os.path.exists(json_path):
            print(f"[-] 未找到文件: {json_path}，已跳过。")
            continue

        print(f"\n========== 开始处理: {json_filename} -> {folder_name} ==========")

        with open(json_path, 'r', encoding='utf-8') as f:
            try:
                data = json.load(f)
            except json.JSONDecodeError:
                print(f"[-] 解析 {json_filename} 失败，请检查文件格式。")
                continue

        infos = data.get("Data", {}).get("Infos", [])

        for item in infos:
            name = item.get("Name", "未命名")
            file_url = item.get("FileUrl", "")
            md5 = item.get("MD5", "")

            if not file_url or not md5:
                continue

            if md5 in processed_md5:
                print(f"[*] 跳过已处理: {name} (MD5: {md5})")
                continue

            safe_name = sanitize_filename(name)
            if not safe_name:
                safe_name = "未命名"

            print(f"[+] 正在下载并提取: {name} ... ", end="")

            try:
                # 1. 下载压缩包
                response = requests.get(file_url, stream=True, timeout=15)
                if response.status_code != 200:
                    print(f"下载失败 (状态码: {response.status_code})")
                    continue

                with tempfile.TemporaryDirectory() as temp_dir:
                    zip_path = os.path.join(temp_dir, "temp.zip")

                    with open(zip_path, 'wb') as zf:
                        for chunk in response.iter_content(chunk_size=8192):
                            if chunk:
                                zf.write(chunk)

                    # 2. 从压缩包中直接“抽”出文件，不进行全量解压！
                    try:
                        with zipfile.ZipFile(zip_path, 'r') as zip_ref:
                            info = find_background(zip_ref)
                            if info is None:
                                print("未找到阅读底图。")
                                continue

                            _, ext = os.path.splitext(info.filename)
                            final_filename = f"{safe_name}_{md5}{ext}"
                            final_filepath = os.path.join(target_folder, final_filename)

                            # 直接使用文件流读取内部文件并保存到外面
                            with zip_ref.open(info) as source_file:
                                with open(final_filepath, 'wb') as target_file:
                                    shutil.copyfileobj(source_file, target_file)

                            processed_md5.add(md5)
                            record_md5(md5)
                            print(f"提取成功！(格式: {ext})")

                    except zipfile.BadZipFile:
                        print("压缩包损坏或无效。")
                        continue

            except Exception as e:
                print(f"发生异常: {str(e)}")

    print("\n========== 所有任务处理完毕 ==========")


if __name__ == "__main__":
    process_themes()
