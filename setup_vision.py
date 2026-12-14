"""確認 Ollama 有看得懂圖片的模型；一個都沒有才下載 qwen2.5vl:7b。"""
import subprocess
import ocr

names = ocr._models()
vis = [n for n in names if ocr._has_vision(n)]
print('已安裝：', names)
print('有 vision 能力：', vis or '無')
if not vis:
    print('沒有看圖模型，下載 qwen2.5vl:7b …', flush=True)
    subprocess.run(['ollama', 'pull', 'qwen2.5vl:7b'])
print('自動選用：', ocr.pick_model())
