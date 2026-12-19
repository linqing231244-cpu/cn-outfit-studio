import os, secrets, json
from pathlib import Path
from flask import Flask, request, jsonify, render_template_string
from flask import send_from_directory
from skill.scripts.choices import catalog, resolve
from openai import OpenAI, APIConnectionError, APIStatusError, APITimeoutError
app=Flask(__name__)
app.config['MAX_CONTENT_LENGTH']=12*1024*1024
ROOT=Path(__file__).parent/'skill'
RULES=(ROOT/'SKILL.md').read_text(encoding='utf-8')+'\n'+(ROOT/'references/selection.md').read_text(encoding='utf-8')
@app.get('/health')
def health(): return {'status':'ok','version':'9.0','model_configured':bool(os.getenv('OPENAI_API_KEY')),'stage':'planning_only'}
@app.get('/')
def studio():
    return send_from_directory(app.root_path, 'index.html')

@app.get('/api/catalog')
def style_catalog():
    styles, colors = catalog()
    return jsonify(styles=styles, colors=colors)

@app.post('/api/choices')
def parse_choice():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or not isinstance(payload.get('choice'), str):
        return jsonify(error='choice must be a string'), 400
    return jsonify(result=resolve(payload['choice']))

@app.get('/research')
def home(): return render_template_string('''<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>CN Outfit Studio</title><style>body{font:16px system-ui;background:#f4f2ed;color:#222;max-width:640px;margin:auto;padding:24px}input,select,button{box-sizing:border-box;width:100%;padding:12px;margin:6px 0 16px;border:1px solid #aaa;border-radius:8px}button{background:#222;color:white}pre{white-space:pre-wrap;overflow-wrap:anywhere}</style><h1>CN Outfit Studio</h1><p>V9.0 · 方案研究原型（尚未接入试穿和验收）</p><form id="f"><label>访问口令<input name="password" type="password" required></label><label>城市<input name="city" required></label><label>性别<select name="gender"><option>男</option><option>女</option></select></label><label>身高 cm<input name="height" type="number" required></label><label>体重 kg<input name="weight" type="number" required></label><label>预算 元<input name="budget" type="number" required></label><label>季节<input name="season" required></label><label>风格<input name="style" required></label><label>原照（将发送给模型分析）<input name="photo" type="file" accept="image/jpeg,image/png,image/webp" required></label><button>开始方案研究</button></form><pre id="out"></pre><script>f.onsubmit=async e=>{e.preventDefault();out.textContent='正在研究…';try{let r=await fetch('/plan',{method:'POST',body:new FormData(f)});let j=await r.json();out.textContent=j.plan||j.error}catch(e){out.textContent='请求失败，请稍后重试'}};</script></html>''')
@app.post('/plan')
def plan():
    password=os.getenv('APP_PASSWORD','')
    if not password or not secrets.compare_digest(request.form.get('password','').encode('utf-8'),password.encode('utf-8')): return jsonify(error='访问口令错误或服务尚未配置'),403
    if not os.getenv('OPENAI_API_KEY'): return jsonify(error='尚未配置模型接口'),503
    photo=request.files.get('photo')
    if not photo or photo.mimetype not in ('image/jpeg','image/png','image/webp'): return jsonify(error='请上传有效原照'),400
    import base64
    raw = photo.read()
    from io import BytesIO
    from PIL import Image
    try:
        with Image.open(BytesIO(raw)) as uploaded:
            if (uploaded.format not in ('JPEG', 'PNG', 'WEBP') or
                    Image.MIME.get(uploaded.format) != photo.mimetype or
                    uploaded.width * uploaded.height > 25000000):
                return jsonify(error='Invalid image format or dimensions'), 400
            uploaded.verify()
        with Image.open(BytesIO(raw)) as uploaded:
            uploaded.load()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return jsonify(error='Invalid photo'), 400
    data=base64.b64encode(raw).decode()
    profile={k:request.form.get(k,'')[:200] for k in ('city','gender','height','weight','budget','season','style')}
    try:
        result=OpenAI(api_key=os.environ['OPENAI_API_KEY'].strip(),timeout=90,max_retries=0).responses.create(model=os.getenv('TEXT_MODEL','gpt-4.1-mini'),instructions=RULES+'\n本接口仅进行初步方案研究，不执行商品核验、生图或终审。不得声称已通过，未知字段明确标注，禁止编造商品链接。',input=[{'role':'user','content':[{'type':'input_text','text':json.dumps(profile,ensure_ascii=False)},{'type':'input_image','image_url':f'data:{photo.mimetype};base64,{data}'}]}],store=False)
        return jsonify(plan=result.output_text,status='pending_verification')
    except APITimeoutError:
        return jsonify(error='模型响应超时，请稍后重试。'), 504
    except APIConnectionError:
        return jsonify(error='后端连接模型服务失败，请稍后重试。'), 503
    except APIStatusError as exc:
        status = exc.status_code
        messages = {
            401: 'OpenAI 拒绝了 API 密钥，请在 Render 更新 OPENAI_API_KEY。',
            403: 'OpenAI 拒绝了当前项目的访问，请检查项目权限和服务可用区域。',
            404: '当前项目无法访问所配置的模型，请检查 TEXT_MODEL。',
            429: '模型请求达到速率限制，请稍后重试。',
            400: '模型服务拒绝了请求参数，请联系管理员查看错误分类。'
        }
        quota = exc.code in ('insufficient_quota', 'billing_hard_limit_reached', 'credit_balance_exhausted')
        message = 'OpenAI 报告该项目的 API 可用额度不足，请检查项目账单和用量限制。' if quota else messages.get(status, '模型服务暂时无法处理请求。')
        app.logger.warning('plan upstream status=%s code=%s', status, exc.code if isinstance(exc.code, str) and exc.code.isidentifier() else 'unknown')
        return jsonify(error=message), 503 if status == 429 else 502
    except Exception as exc:
        app.logger.error('plan failure type=%s', type(exc).__name__)
        return jsonify(error='后端处理模型响应失败，请联系管理员查看日志。'), 502
