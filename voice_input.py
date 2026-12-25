"""Mandarin dictation on the local computer. Only reviewed text goes to chat."""
from functools import lru_cache
from pathlib import Path
from io import BytesIO
import json
import re
import wave

import streamlit as st

MODEL = Path(__file__).resolve().parent / "speech_models" / "vosk-model-small-cn-0.22"
LIMIT = 60


@lru_cache(maxsize=1)
def local_model():
    from vosk import Model, SetLogLevel
    SetLogLevel(-1)
    return Model(str(MODEL))


def decode(raw):
    if len(raw) > 16000 * LIMIT * 2 + 4096:
        raise ValueError("录音过长，请分成 60 秒以内的短句。")
    try:
        with wave.open(BytesIO(raw), "rb") as audio:
            if (audio.getnchannels(),audio.getsampwidth(),audio.getframerate()) != (1,2,16000):
                raise ValueError("需要 16 kHz 单声道录音，请重新录制。")
            size = audio.getnframes()
            if not 4000 <= size <= LIMIT * 16000:
                raise ValueError("请录制 0.25 到 60 秒的语音。")
            pcm = audio.readframes(size)
            if len(pcm) != size * 2:
                raise ValueError("录音不完整，请重试。")
            return pcm
    except (wave.Error, EOFError) as exc:
        raise ValueError("无法读取录音，请重试。") from exc


def model_ready():
    return all((MODEL/path).is_file() for path in
               ("am/final.mdl","conf/model.conf","graph/HCLr.fst","graph/Gr.fst","ivector/splice.conf"))


def vosk_transcribe(raw):
    pcm = decode(raw)
    if not model_ready():
        raise ValueError("未安装本地中文模型，请使用文字输入。")
    from vosk import KaldiRecognizer
    rec = KaldiRecognizer(local_model(),16000)
    parts = []
    for i in range(0,len(pcm),8000):
        if rec.AcceptWaveform(pcm[i:i+8000]):
            parts.append(json.loads(rec.Result()).get("text",""))
    parts.append(json.loads(rec.FinalResult()).get("text",""))
    text = "，".join(p.strip() for p in parts if p.strip())
    return re.sub(r"(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff])","",text)


SENSE = MODEL.parent / "sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2024-07-17"


def sense_ready():
    from importlib.util import find_spec
    return (SENSE/"model.int8.onnx").is_file() and (SENSE/"tokens.txt").is_file() and find_spec("sherpa_onnx") is not None


@lru_cache(maxsize=1)
def sense_model():
    import sherpa_onnx
    return sherpa_onnx.OfflineRecognizer.from_sense_voice(
        model=str(SENSE/"model.int8.onnx"), tokens=str(SENSE/"tokens.txt"),
        num_threads=4, language="zh", use_itn=True)


def transcribe(raw):
    if not sense_ready():
        return vosk_transcribe(raw)
    import numpy as np
    samples=np.frombuffer(decode(raw),dtype="<i2").astype(np.float32)/32768
    if np.max(np.abs(samples)) < 0.001:
        return ""
    model=sense_model()
    parts=[]
    while len(samples):
        end=len(samples)
        if end>26*16000:
            # Split longer clips near the quietest 200 ms, keeping all samples.
            energy=np.mean(samples[18*16000:24*16000].reshape(-1,3200)**2,axis=1)
            end=18*16000+int(np.argmin(energy))*3200+1600
        chunk,samples=samples[:end],samples[end:]
        if np.max(np.abs(chunk)) < 0.001:
            continue
        stream=model.create_stream()
        stream.accept_waveform(16000,chunk)
        model.decode_stream(stream)
        text=stream.result.text.strip()
        if text and re.search(r"\w",text):
            if parts and parts[-1][-1] not in "，。？！；：,.?!":
                parts.append("，")
            parts.append(text)
    return "".join(parts)


def dictation(key):
    if not sense_ready() and not model_ready():
        st.caption("本机未安装中文语音模型，仍可使用文字输入。")
        return ""
    s=st.session_state
    if s.get("mic_turn") != key:
        s.mic_turn=key
        s.mic_version=0
        s.pop("mic_review",None)
    if not sense_ready():
        st.caption("当前使用备用识别模型，可能缺少标点。")
    clip = st.audio_input("普通话语音输入 · 点击录音，再点停止（最多 60 秒）",
                          help="本机转写，请自然停顿，核对自动标点和医学用词后再发送。只用虚构病例。",key=f"mic_{key}_{s.mic_version}")
    previous=s.get("mic_review")
    if clip is None:
        if previous:
            if s.get(key)==previous["draft"]:
                s[key]=previous["before"]
            s.pop("mic_review",None)
            s.mic_version+=1
        return str(s.mic_version)
    if previous is None or previous["id"]!=clip.file_id:
        before=s.get(key,"")
        if previous and before==previous["draft"]:
            before=previous["before"]
        draft=before
        error=""
        try:
            with st.spinner("本机转写中…"):
                detected=transcribe(clip.getvalue())
            if not detected:
                error="未识别到语音，请重录或直接输入。"
            elif len(before)+len(detected)+bool(before)>1500:
                error="合并后超过 1500 字。原草稿已保留，请缩短录音。"
            else:
                draft="\n".join(filter(None,(before,detected)))
        except ValueError as exc:
            error=str(exc)
        except Exception:
            error="本机转写不可用，请检查中文模型或使用文字输入。"
        s[key]=draft
        s.mic_review=dict(id=clip.file_id,before=before,draft=draft,error=error)
    review=s.mic_review
    if review["error"]:
        st.warning(review["error"])
    else:
        st.caption("转写已放入下方草稿，请核对病名、左右手和医嘱。录音不发给 DeepSeek。")
    if st.button("放弃本次录音并恢复原草稿",key="undo_"+key):
        s[key]=review["before"]
        s.pop("mic_review",None)
        s.mic_version+=1
        st.rerun()
    return clip.file_id
