#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""抖音与 TikTok 视频分析工具 - Web 可视化界面"""
import sys
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')
from flask import Flask, render_template, request, jsonify, Response
import json
import hashlib
import re
import os
from pathlib import Path
from datetime import datetime
from urllib.parse import urlparse
import threading
import queue
from .tiktok_viral_analyzer import TikTokSearchChainError, TikTokViralAnalyzer, safe_error_message
from .paths import PROJECT_ROOT
from .ai_analyzer import AIAnalyzer
from . import douyin_discovery, local_vision, public_discovery
from .checkpoint_store import CheckpointStore
from .libtv_analyzer import LIBTV_CLI_PAGE, LibTVAuthManager
from .model_providers import model_is_ready, normalize_model_config
from .shot_analyzers import ShotLoomCoreAnalyzer, normalize_shot_config

app = Flask(
    __name__,
    template_folder=str(PROJECT_ROOT / "templates"),
    static_folder=str(PROJECT_ROOT / "static"),
)
CONFIG_PATH = PROJECT_ROOT / "config.json"
IS_EDGE_RUNTIME = os.environ.get('VIRALX_RUNTIME', '').lower() == 'edgeone'


def _env_number(name, fallback, cast):
    value = os.environ.get(name)
    if value in (None, ''):
        return fallback
    try:
        return cast(value)
    except (TypeError, ValueError):
        return fallback


MAX_ANALYZE_VIDEOS = max(
    1,
    min(_env_number('VIRALX_MAX_ANALYZE_VIDEOS', 5, int), 5),
)

DEFAULT_CONFIG = {
    'workflow_version': 3,
    'rapidapi_key': '',
    'analysis_mode': 'pipeline',
    'libtv_concurrency': 2,
    'shot_engine': 'direct',
    'shot_model_source': 'inherit',
    'shot_model_api_key': '',
    'shot_model_base_url': 'https://dashscope.aliyuncs.com/compatible-mode/v1',
    'shot_model_name': 'qwen3.8-flash',
    'shot_scene_threshold': 27.0,
    'tk_note_asr_backend': 'auto',
    'tk_note_language': 'auto',
    'tk_note_cookies_from_browser': '',
    'tk_note_proxy': '',
    'tk_note_timeout': 1800,
    'video_cache_dir': './video_cache',
    'model_provider': 'qwen',
    'model_protocol': 'openai',
    'model_api_key': '',
    'model_base_url': 'https://dashscope.aliyuncs.com/compatible-mode/v1',
    'model_name': 'qwen3.8-flash',
    'gemini_api_key': '',
    'gemini_model': 'gemini-3.8-flash',
    'openrouter_api_key': '',
    'openrouter_model': 'openrouter/auto',
    'minimax_api_key': '',
    'minimax_base_url': 'https://api.minimaxi.com/anthropic',
    'minimax_model': 'MiniMax-M2.7',
    'search_keywords': [],
    'min_likes': 5000,
    'output_dir': './data',
}

def load_config():
    """从本地配置和环境变量加载配置；环境变量始终优先。"""
    loaded = {}
    if CONFIG_PATH.exists():
        loaded = json.loads(CONFIG_PATH.read_text(encoding='utf-8'))
        loaded = {key: value for key, value in loaded.items() if key in DEFAULT_CONFIG}
    merged = {**DEFAULT_CONFIG, **loaded}
    try:
        workflow_version = int(loaded.get('workflow_version', 0) or 0)
    except (TypeError, ValueError):
        workflow_version = 0
    if workflow_version < 3:
        # v1/v2 shipped ShotLoom as an implicit mandatory stage. v3 makes the
        # final vision model read the original video by default; the old engines
        # remain available as explicit professional modes.
        if str(loaded.get('shot_engine') or '').lower() in {'', 'auto', 'shotloom'}:
            merged['shot_engine'] = 'direct'
        merged['shot_model_source'] = 'inherit'
        merged['workflow_version'] = 3

    env_map = {
        'RAPIDAPI_KEY': ('rapidapi_key', str),
        'ANALYSIS_MODE': ('analysis_mode', str),
        'LIBTV_CONCURRENCY': ('libtv_concurrency', int),
        'VIRALX_SHOT_ENGINE': ('shot_engine', str),
        'SHOT_MODEL_SOURCE': ('shot_model_source', str),
        'SHOT_MODEL_API_KEY': ('shot_model_api_key', str),
        'SHOT_MODEL_BASE_URL': ('shot_model_base_url', str),
        'SHOT_MODEL_NAME': ('shot_model_name', str),
        'SHOT_SCENE_THRESHOLD': ('shot_scene_threshold', float),
        'TK_NOTE_ASR_BACKEND': ('tk_note_asr_backend', str),
        'TK_NOTE_LANGUAGE': ('tk_note_language', str),
        'TK_NOTE_COOKIES_FROM_BROWSER': ('tk_note_cookies_from_browser', str),
        'TK_NOTE_PROXY': ('tk_note_proxy', str),
        'TK_NOTE_TIMEOUT': ('tk_note_timeout', float),
        'MODEL_PROVIDER': ('model_provider', str),
        'MODEL_PROTOCOL': ('model_protocol', str),
        'MODEL_API_KEY': ('model_api_key', str),
        'MODEL_BASE_URL': ('model_base_url', str),
        'MODEL_NAME': ('model_name', str),
        'GEMINI_API_KEY': ('gemini_api_key', str),
        'GEMINI_MODEL': ('gemini_model', str),
        'OPENROUTER_API_KEY': ('openrouter_api_key', str),
        'OPENROUTER_MODEL': ('openrouter_model', str),
        'MINIMAX_API_KEY': ('minimax_api_key', str),
        'MINIMAX_BASE_URL': ('minimax_base_url', str),
        'MINIMAX_MODEL': ('minimax_model', str),
        'MIN_LIKES': ('min_likes', int),
        'VIRALX_OUTPUT_DIR': ('output_dir', str),
        'VIRALX_VIDEO_CACHE_DIR': ('video_cache_dir', str),
    }
    for env_name, (config_name, cast) in env_map.items():
        value = os.environ.get(env_name)
        if value in (None, ''):
            continue
        try:
            merged[config_name] = cast(value)
        except (TypeError, ValueError):
            continue

    # Douyin may omit public engagement counts. Apply a threshold only if configured.
    if 'min_likes' not in loaded and not os.environ.get('MIN_LIKES'):
        merged['douyin_min_likes'] = 0
    keyword_value = os.environ.get('VIRALX_SEARCH_KEYWORDS', '')
    if keyword_value:
        merged['search_keywords'] = [
            item.strip() for item in keyword_value.split(',') if item.strip()
        ]

    if IS_EDGE_RUNTIME:
        merged['output_dir'] = os.environ.get('VIRALX_OUTPUT_DIR', '/tmp/viralx/data')
        merged['video_cache_dir'] = os.environ.get('VIRALX_VIDEO_CACHE_DIR', '/tmp/viralx/video_cache')
        merged['tk_note_timeout'] = min(float(merged.get('tk_note_timeout', 90)), 90)
    return normalize_model_config(merged, allow_private_custom=not IS_EDGE_RUNTIME)

def save_config(data):
    """保存配置到 config.json"""
    if IS_EDGE_RUNTIME:
        raise RuntimeError('云端设置由 EdgeOne 环境变量管理，不能从网页写入')
    clean_data = {key: value for key, value in (data or {}).items() if key in DEFAULT_CONFIG}
    merged = {**DEFAULT_CONFIG, **clean_data}
    CONFIG_PATH.write_text(json.dumps(merged, indent=2, ensure_ascii=False), encoding='utf-8')


def is_video_url(value):
    """判断输入是否为可交给 yt-dlp 的 HTTP(S) 视频链接。"""
    try:
        parsed = urlparse((value or '').strip())
        return parsed.scheme in {'http', 'https'} and bool(parsed.netloc)
    except ValueError:
        return False


def direct_video_data(video_url):
    """为抖音/TikTok 直链构建统一的视频数据结构。"""
    video_id = hashlib.sha256(video_url.encode('utf-8')).hexdigest()[:20]
    host = urlparse(video_url).netloc.lower()
    if host.startswith('www.'):
        host = host[4:]
    result = {
        'video_id': video_id,
        'title': f'视频链接 · {host}',
        'author': host,
        'likes': 0,
        'comments': 0,
        'shares': 0,
        'views': 0,
        'cover': '',
        'duration': 0,
        'source_url': video_url,
    }
    if re.search(r'(^|\.)(ies)?douyin\.com$', host):
        result['platform'] = 'douyin'
    elif re.search(r'(^|\.)tiktok\.com$', host):
        result['platform'] = 'tiktok'
    return result

# 全局配置
config = load_config()
libtv_auth = LibTVAuthManager(PROJECT_ROOT)

@app.route('/')
def index():
    return render_template('index.html')

@app.get('/studio.html')
def studio():
    return app.send_static_file('studio.html')

@app.route('/settings')
def settings_page():
    return render_template('settings.html')

@app.route('/api/settings', methods=['GET'])
def get_settings():
    """获取当前配置"""
    return jsonify(config)

@app.route('/api/settings', methods=['POST'])
def save_settings():
    """保存配置"""
    try:
        data = request.json
        save_config(data)
        global config
        config = load_config()
        return jsonify({'status': 'success'})
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500


@app.route('/api/libtv/auth/status', methods=['GET'])
def libtv_auth_status():
    """Return official CLI login state without reading or exposing credentials."""
    if IS_EDGE_RUNTIME:
        return jsonify({
            'state': 'local_only',
            'connected': False,
            'cli_installed': False,
            'login_url': '',
            'message': 'LibTV 网页授权只适用于本地 ViralX；云端请选择模型 API。',
            'install_url': LIBTV_CLI_PAGE,
        }), 400
    return jsonify(libtv_auth.status(force=request.args.get('refresh') == '1'))


@app.route('/api/libtv/auth/start', methods=['POST'])
def libtv_auth_start():
    """Start ``libtv login web`` and return only the official authorization URL."""
    if IS_EDGE_RUNTIME:
        return libtv_auth_status()
    state = libtv_auth.start_login()
    status_code = 200 if state.get('state') != 'unavailable' else 503
    return jsonify(state), status_code


@app.route('/api/libtv/auth/logout', methods=['POST'])
def libtv_auth_logout():
    """Disconnect the local official CLI account."""
    if IS_EDGE_RUNTIME:
        return libtv_auth_status()
    return jsonify(libtv_auth.logout())


@app.route('/api/health', methods=['GET'])
def health():
    """返回不含密钥的运行状态，供本地与 EdgeOne 前端探活。"""
    return jsonify(build_health_payload())


def _local_model(config):
    return bool(not config.get('model_api_key') and not config.get('model_config_error')
                and normalize_shot_config(config)['engine'] == 'direct' and local_vision.vision_dir())


def keyword_search_platforms(config):
    if public_discovery.enabled():
        return ['douyin', 'tiktok']
    return ['tiktok'] if config.get('rapidapi_key') else []


def build_health_payload(config_override=None, runtime_override=None):
    """Build a credential-safe readiness payload for local and public workers."""
    current_config = dict(config_override) if config_override is not None else load_config()
    runtime = runtime_override or ('edgeone' if IS_EDGE_RUNTIME else 'local')
    mode = str(current_config.get('analysis_mode', 'pipeline')).lower()
    provider = current_config.get('model_provider', 'openai')
    local = _local_model(current_config)
    public_search = not current_config.get('rapidapi_key') and public_discovery.enabled()
    libtv_state = (
        {
            'state': 'local_only',
            'connected': False,
            'cli_installed': False,
            'message': 'LibTV CLI 网页授权仅适用于本地运行。',
        }
        if IS_EDGE_RUNTIME
        else libtv_auth.status()
    )
    readiness = {
        'libtv': bool(libtv_state.get('connected')),
        'model': local or model_is_ready(current_config),
    }
    shot_config = normalize_shot_config(current_config)
    shotloom_state = ShotLoomCoreAnalyzer(current_config).status()
    if IS_EDGE_RUNTIME:
        shotloom_state.update({
            'ready': False,
            'message': 'Edge 运行时不能读取原视频；请使用 ViralX Worker 运行 TK Note 与原片视觉分析。',
        })
    engine = shot_config['engine']
    engine_ready = {
        'direct': local or bool(readiness['model'] and current_config.get('model_supports_vision')),
        'auto': bool(shotloom_state.get('ready') or readiness['libtv']),
        'shotloom': bool(shotloom_state.get('ready')),
        'libtv': readiness['libtv'],
        'skip': True,
    }.get(engine, False)
    readiness['shot'] = engine_ready
    readiness['pipeline'] = engine_ready and (readiness['model'] or engine == 'skip')
    return {
        'status': 'ok',
        'runtime': runtime,
        'keyword_search_platforms': keyword_search_platforms(current_config),
        'keyword_search_provider': 'public-index' if public_search else TikTokViralAnalyzer.SEARCH_PROVIDER,
        'keyword_search_strategy': 'index-then-verify' if public_search else TikTokViralAnalyzer.SEARCH_STRATEGY,
        'analysis_provider': 'local-qwen' if local else provider,
        'vision_model': local_vision.MODEL if local else None,
        'analysis_ready': readiness.get(mode, False),
        'configuration_issues': {
            'model': str(current_config.get('model_config_error') or '')[:240],
        },
        'configured': {
            **readiness,
            'keyword_search': public_search or bool(current_config.get('rapidapi_key')),
        },
        'shot': {
            'engine': engine,
            'ready': engine_ready,
            'collection_only': engine == 'skip',
            'shotloom': shotloom_state,
        },
        'libtv': {
            'auth': 'web',
            'scope': 'local',
            'connection_state': libtv_state.get('state', 'disconnected'),
            'connected': bool(libtv_state.get('connected')),
            'cli_installed': bool(libtv_state.get('cli_installed')),
        },
        'limits': {
            'max_videos': MAX_ANALYZE_VIDEOS,
            'request_seconds': 120 if IS_EDGE_RUNTIME else None,
        },
        'exports': {
            'obsidian': 'browser' if IS_EDGE_RUNTIME else 'filesystem',
        },
    }

def _create_ai_analyzer(current_config):
    return AIAnalyzer(
        api_key=current_config.get('minimax_api_key'),
        base_url=current_config.get('minimax_base_url'),
        model=current_config.get('minimax_model'),
        analysis_mode=current_config.get('analysis_mode', 'pipeline'),
        model_provider=current_config.get('model_provider', 'openai'),
        model_protocol=current_config.get('model_protocol', 'openai'),
        model_api_key=current_config.get('model_api_key', ''),
        model_base_url=current_config.get('model_base_url', ''),
        model_name=current_config.get('model_name', ''),
        video_cache_dir=current_config.get('video_cache_dir', './video_cache'),
        tk_note_asr_backend='none' if _local_model(current_config) else current_config.get('tk_note_asr_backend', 'auto'),
        tk_note_language=current_config.get('tk_note_language', 'auto'),
        tk_note_cookies_from_browser=current_config.get('tk_note_cookies_from_browser', ''),
        tk_note_proxy=current_config.get('tk_note_proxy', ''),
        tk_note_timeout=current_config.get('tk_note_timeout', 1800),
        shot_engine=current_config.get('shot_engine', 'direct'),
        shot_model_source=current_config.get('shot_model_source', 'inherit'),
        shot_model_api_key=current_config.get('shot_model_api_key', ''),
        shot_model_base_url=current_config.get('shot_model_base_url', ''),
        shot_model_name=current_config.get('shot_model_name', ''),
        shot_scene_threshold=current_config.get('shot_scene_threshold', 27.0),
    )


def _checkpoint_store(current_config):
    retention = max(1, min(_env_number('VIRALX_RETENTION_HOURS', 24, int), 24 * 30))
    return CheckpointStore(current_config.get('video_cache_dir', './video_cache'), retention)


def build_analyze_response(config_override=None, max_videos=None):
    """
    执行分析 — 流式响应。
    边并发分析视频边返回结果，前端逐个看到分析完成。
    """
    data = request.get_json(silent=True) or {}
    keyword = (data.get('keyword') or '').strip()
    refresh = data.get('refresh', False)
    product_name = data.get('product_name', '')
    product_info = data.get('product_info', '')
    target_video_id = str(data.get('target_video_id') or '').strip()
    platform = data.get('platform', 'tiktok')

    def generate():
        current_config = {}
        try:
            current_config = dict(config_override) if config_override is not None else load_config()
            video_limit = max(1, min(int(max_videos or MAX_ANALYZE_VIDEOS), MAX_ANALYZE_VIDEOS))

            if not keyword:
                yield json.dumps({'status': 'error', 'message': '请输入关键词或抖音/TikTok 视频链接', 'done': True}, ensure_ascii=False) + '\n'
                return

            # Direct links determine their own source, regardless of the selected tab.
            tiktok = None
            media_urls = {}
            search_term, notice = keyword, ''
            if _local_model(current_config):
                video_limit = min(2, video_limit)
            if is_video_url(keyword):
                yield json.dumps({
                    'status': 'progress', 'stage': 'discovery', 'stage_status': 'skipped',
                    'stage_label': '已提供视频直链，跳过关键词搜索', 'stage_progress': 12,
                }, ensure_ascii=False) + '\n'
                video_data = [direct_video_data(keyword)]
                video_urls = {video_data[0]['video_id']: keyword}
            else:
                if platform not in ('douyin', 'tiktok'):
                    yield json.dumps({'status': 'error', 'message': '请选择抖音或 TikTok。', 'done': True}, ensure_ascii=False) + '\n'
                    return
                if platform == 'douyin' and not public_discovery.enabled():
                    yield json.dumps({'status': 'error', 'message': '当前服务未开启抖音关键词搜索，可直接粘贴抖音视频链接。', 'done': True}, ensure_ascii=False) + '\n'
                    return
                label = '抖音' if platform == 'douyin' else 'TikTok'
                yield json.dumps({
                    'status': 'progress', 'stage': 'discovery', 'stage_status': 'running',
                    'stage_label': f'正在搜索 {label} 原帖，核实内容和互动数据', 'stage_progress': 6, 'platform': platform,
                }, ensure_ascii=False) + '\n'
                if platform == 'douyin':
                    video_limit = min(2, video_limit)
                    minimum = current_config.get('douyin_min_likes', current_config['min_likes'])
                    video_data, search_term, notice = douyin_discovery.discover(
                        keyword, 0 if data.get('include_below_minimum') is True else minimum,
                        current_config['video_cache_dir'], bool(refresh),
                    )
                    # Never send temporary media links to the UI, prompt, checkpoints or exports.
                    media_urls = {v['video_id']: v.pop('_media_transport_url', '') for v in video_data}
                elif current_config.get('rapidapi_key'):
                    tiktok = TikTokViralAnalyzer(current_config['output_dir'])
                    tiktok.api_key = current_config['rapidapi_key']
                    videos = tiktok.search_viral_videos(keyword, current_config['min_likes'], count=30)
                    media_urls = {
                        str(v.get('video_id') or ''): str(v.get('_media_transport_url') or '')
                        for v in videos
                        if v.get('video_id') and v.get('_media_transport_url')
                    }
                    video_data = [tiktok.extract_video_info(v) for v in videos]
                elif public_discovery.enabled():
                    video_limit = min(2, video_limit)
                    video_data, search_term, notice = public_discovery.discover(
                        keyword, 0 if data.get('include_below_minimum') is True else current_config['min_likes'],
                        current_config['video_cache_dir'], bool(refresh),
                    )
                else:
                    yield json.dumps({
                        'status': 'error',
                        'message': 'TikTok 关键词发现尚未配置 RapidAPI Key；同一 Key 用于已订阅的多源搜索链，也可以直接粘贴视频链接',
                        'done': True,
                    }, ensure_ascii=False) + '\n'
                    return
                if target_video_id:
                    video_data = [
                        video for video in video_data
                        if str(video.get('video_id') or '') == target_video_id
                    ]
                    if not video_data:
                        yield json.dumps({
                            'status': 'error',
                            'message': '重新搜索已完成，但暂时没有找回这条视频。请重新运行关键词搜索以获得新的可采集候选。',
                            'done': True,
                        }, ensure_ascii=False) + '\n'
                        return
                video_urls = {
                    v['video_id']: v['source_url']
                    for v in video_data
                    if v.get('source_url')
                }

            if not video_data:
                message = tiktok.empty_result_message() if tiktok else '未找到相关视频'
                yield json.dumps({'status': 'error', 'message': message, 'done': True}, ensure_ascii=False) + '\n'
                return

            def hot_score(item):
                return (
                    item.get('search_relevance', 0) * 1_000_000
                    + item.get('likes', 0)
                    + item.get('comments', 0) * 5
                    + item.get('shares', 0) * 2
                )

            found = len(video_data)
            video_data = sorted(video_data, key=hot_score, reverse=True)[:video_limit]
            if not is_video_url(keyword):
                for item in video_data:
                    item['platform'] = platform
                fields = ('video_id', 'author', 'title', 'source_url', 'likes', 'views', 'duration', 'discovery_source', 'platform')
                yield json.dumps({
                    'status': 'progress', 'stage': 'discovery', 'stage_status': 'complete',
                    'stage_label': f'找到 {found} 条相关视频，正在分析其中 {len(video_data)} 条',
                    'stage_progress': 18, 'query': search_term, 'notice': notice, 'platform': platform,
                    'candidates': [{key: item.get(key) for key in fields} for item in video_data],
                }, ensure_ascii=False) + '\n'
            target_product = str(product_name or (keyword if not is_video_url(keyword) else '')).strip()
            for item in video_data:
                item['search_query'] = keyword if not is_video_url(keyword) else ''
                item['target_product'] = target_product
            if tiktok:
                for item in video_data:
                    try:
                        item['comments_data'] = tiktok.get_video_comments(item['video_id'])
                    except Exception as exc:
                        print(f"[评论抓取失败] {exc}")
                        item['comments_data'] = []
            else:
                for item in video_data:
                    item['comments_data'] = []

            # 创建 AI 分析器
            ai = _create_ai_analyzer(current_config)
            task_store = _checkpoint_store(current_config)

            # Run the local pipeline in a worker so stage callbacks can stream
            # to the browser while collection, shot evidence, and the model are busy.
            events = queue.Queue()

            def progress_callback(event):
                events.put(('stage', event))

            def run_pipeline():
                try:
                    for item in ai.batch_analyze_streaming(
                        video_data,
                        max_videos=video_limit,
                        video_urls=video_urls,
                        media_urls=media_urls,
                        product_name=product_name,
                        product_info=product_info,
                        force_collect=bool(refresh),
                        progress_callback=progress_callback,
                    ):
                        events.put(('video', item))
                except Exception as exc:
                    events.put(('exception', exc))
                finally:
                    events.put(('done', None))

            threading.Thread(target=run_pipeline, daemon=True).start()
            results = []
            while True:
                event_type, payload = events.get()
                if event_type == 'stage':
                    yield json.dumps(payload, ensure_ascii=False) + '\n'
                elif event_type == 'video':
                    if (
                        payload.get('pipeline_stage') == 'final-analysis'
                        and payload.get('pipeline_status') != 'completed'
                        and payload.get('evidence_status') == 'merged'
                        and payload.get('evidence_bundle')
                    ):
                        checkpoint = task_store.create_final_checkpoint(payload)
                        payload.update({
                            'task_id': checkpoint['task_id'],
                            'resumable_stage': checkpoint['resumable_stage'],
                            'retry_scope': checkpoint['retry_scope'],
                            'checkpoint_expires_at': checkpoint['expires_at'],
                        })
                    results.append(payload)
                    result_stage = payload.get('pipeline_stage') or 'final-analysis'
                    result_failed = payload.get('pipeline_status') != 'completed'
                    result_state = payload.get('pipeline_status') or 'error'
                    yield json.dumps({
                        'status': 'progress',
                        'stage': result_stage,
                        'stage_status': 'blocked' if result_state == 'blocked' else ('error' if result_failed else 'complete'),
                        'stage_label': '完整证据链已生成最终报告' if not result_failed else f'{result_stage} 阶段没有完成',
                        'stage_progress': 100 if not result_failed else 0,
                        'done': False,
                        'current': len(results),
                        'total': len(video_data),
                        'video': payload,
                    }, ensure_ascii=False) + '\n'
                elif event_type == 'exception':
                    raise payload
                elif event_type == 'done':
                    break

            # 推送完成信号
            failed_videos = sum(
                1 for item in results if item.get('pipeline_status') != 'completed'
            )
            pending_videos = sum(
                1 for item in results if item.get('shot_status') == 'timeout'
            )
            yield json.dumps({
                'status': 'success',
                'total_videos': len(results),
                'failed_videos': failed_videos,
                'pending_videos': pending_videos,
                'videos': results,
                'source': 'live',
                'done': True
            }, ensure_ascii=False) + '\n'

        except Exception as e:
            secrets = (
                current_config.get('rapidapi_key'),
                current_config.get('model_api_key'),
                current_config.get('shot_model_api_key'),
                current_config.get('gemini_api_key'),
                current_config.get('openrouter_api_key'),
                current_config.get('minimax_api_key'),
            )
            error_payload = {
                'status': 'error',
                'message': safe_error_message(e, secrets),
                'done': True,
            }
            if isinstance(e, public_discovery.BelowMinimum):
                error_payload['error_code'] = 'below_minimum'
            if isinstance(e, douyin_discovery.IndexOnly):
                error_payload.update({'error_code': 'index_only', 'query': keyword, 'candidates': e.candidates})
            if isinstance(e, TikTokSearchChainError):
                error_payload.update({
                    'error_code': e.error_code,
                    'provider_errors': [
                        {
                            **item,
                            'message': safe_error_message(item.get('message'), secrets),
                        }
                        for item in e.provider_errors
                    ],
                    'subscription_links': e.subscription_links,
                })
            yield json.dumps(error_payload, ensure_ascii=False) + '\n'

    return Response(generate(), mimetype='application/x-ndjson', headers={
        'X-Accel-Buffering': 'no',
        'Cache-Control': 'no-cache'
    })


def build_resume_response(task_id, config_override=None):
    """Resume only final synthesis from a server-owned evidence checkpoint."""
    current_config = dict(config_override) if config_override is not None else load_config()
    store = _checkpoint_store(current_config)

    def generate():
        record = None
        try:
            record = store.load(task_id)
            if record.get('resumable_stage') != 'final-analysis':
                raise ValueError('该任务没有可恢复的模型终审检查点')
            store.update(task_id, status='running')
            ai = _create_ai_analyzer(current_config)
            events = queue.Queue()

            def progress_callback(event):
                events.put(event)

            result_holder = {}

            def run_final():
                try:
                    result_holder['video'] = ai.resume_final_analysis(
                        dict(record.get('video') or {}),
                        progress_callback=progress_callback,
                        evidence_bundle_path=(record.get('internal') or {}).get('evidence_bundle_path', ''),
                        raw_model_report_path=(record.get('internal') or {}).get('raw_model_report_path', ''),
                        source_video_path=(record.get('internal') or {}).get('source_video_path', ''),
                    )
                except Exception as exc:
                    result_holder['error'] = exc
                finally:
                    events.put(None)

            threading.Thread(target=run_final, daemon=True).start()
            while True:
                event = events.get()
                if event is None:
                    break
                yield json.dumps(event, ensure_ascii=False) + '\n'
            if result_holder.get('error'):
                raise result_holder['error']
            video = result_holder['video']
            completed = video.get('pipeline_status') == 'completed'
            video.update({
                'task_id': task_id,
                'resumable_stage': '' if completed else 'final-analysis',
                'retry_scope': '' if completed else 'model-only',
                'checkpoint_expires_at': record.get('expires_at', ''),
            })
            public_task = store.update(
                task_id,
                status='completed' if video.get('pipeline_status') == 'completed' else 'ready',
                video=video,
            )
            yield json.dumps({
                'status': 'progress',
                'stage': 'final-analysis',
                'stage_status': 'complete' if video.get('pipeline_status') == 'completed' else 'error',
                'stage_label': '已复用检查点生成最终报告' if video.get('pipeline_status') == 'completed' else '模型终审仍未完成；检查点已保留',
                'stage_progress': 100,
                'video': video,
                'task': public_task,
                'done': False,
            }, ensure_ascii=False) + '\n'
            yield json.dumps({
                'status': 'success',
                'total_videos': 1,
                'failed_videos': 0 if video.get('pipeline_status') == 'completed' else 1,
                'pending_videos': 0,
                'videos': [video],
                'task': public_task,
                'done': True,
            }, ensure_ascii=False) + '\n'
        except (KeyError, ValueError) as exc:
            if record is not None:
                try:
                    store.update(task_id, status='ready')
                except (KeyError, ValueError, OSError):
                    pass
            yield json.dumps({
                'status': 'error',
                'message': '恢复任务不存在、已过期或证据无效。请重新运行这条视频。' if isinstance(exc, KeyError) else str(exc),
                'done': True,
            }, ensure_ascii=False) + '\n'
        except Exception as exc:
            if record is not None:
                try:
                    store.update(task_id, status='ready')
                except (KeyError, ValueError, OSError):
                    pass
            yield json.dumps({
                'status': 'error',
                'message': safe_error_message(exc, (current_config.get('model_api_key'),)),
                'done': True,
            }, ensure_ascii=False) + '\n'

    return Response(generate(), mimetype='application/x-ndjson', headers={
        'X-Accel-Buffering': 'no',
        'Cache-Control': 'no-cache',
    })


@app.route('/api/analyze', methods=['POST'])
def analyze():
    """Execute analysis through the full local Flask runtime."""
    return build_analyze_response()


@app.route('/api/tasks/<task_id>', methods=['GET'])
def task_status(task_id):
    try:
        store = _checkpoint_store(load_config())
        return jsonify(store.public(store.load(task_id)))
    except (KeyError, ValueError):
        return jsonify({'status': 'error', 'message': '任务不存在或已过期'}), 404


@app.route('/api/tasks/<task_id>/resume', methods=['POST'])
def resume_task(task_id):
    return build_resume_response(task_id)

@app.route('/api/keywords', methods=['GET'])
def get_keywords():
    """获取可用的关键词列表"""
    current_config = load_config()
    keywords = []
    for kw in current_config['search_keywords']:
        cache_file = Path(current_config['output_dir']) / f"{kw.replace(' ', '_')}_analysis.json"
        if cache_file.exists():
            keywords.append({'keyword': kw, 'cached': True})
    return jsonify({'keywords': keywords})

@app.route('/api/export-obsidian', methods=['POST'])
def export_obsidian():
    """导出分析结果到 Obsidian"""
    try:
        data = request.json
        title = data.get('title', 'AI 深度拆解')
        content = data.get('content', '')

        # Obsidian 知识库路径
        obsidian_path = Path('E:/我的知识库/07-对话记录')
        folder_path = obsidian_path / '抖音爆款视频分析'

        # 创建文件夹
        folder_path.mkdir(parents=True, exist_ok=True)

        # 生成文件名（带时间戳）
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = f"{timestamp}_{title}.md"
        file_path = folder_path / filename

        # 写入文件
        file_path.write_text(content, encoding='utf-8')

        return jsonify({
            'status': 'success',
            'file_path': str(file_path)
        })
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/api/generate_variants', methods=['POST'])
def generate_variants(config_override=None):
    """基于爆款分析生成 4 种裂变变体脚本"""
    try:
        current_config = dict(config_override) if config_override is not None else load_config()
        data = request.json
        video = data.get('video', {})
        analysis = data.get('analysis', '')

        if not analysis:
            return jsonify({'status': 'error', 'message': '缺少原始视频分析内容'}), 400

        ai = AIAnalyzer(
            analysis_mode=current_config.get('analysis_mode', 'pipeline'),
            model_provider=current_config.get('model_provider', 'openai'),
            model_protocol=current_config.get('model_protocol', 'openai'),
            model_api_key=current_config.get('model_api_key', ''),
            model_base_url=current_config.get('model_base_url', ''),
            model_name=current_config.get('model_name', ''),
        )
        variants = ai.generate_viral_variants(video, analysis)

        return jsonify({
            'status': 'success',
            'variants': variants
        })
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500

@app.route('/api/cache/clear', methods=['POST'])
def clear_cache():
    """清除 AI 分析缓存"""
    try:
        from .ai_analyzer import AICache
        cache = AICache()
        for f in cache.cache_dir.glob("*.json"):
            f.unlink()
        return jsonify({'status': 'success'})
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500

def main():
    """Run the local web interface without changing its legacy entry command."""
    app.run(host='127.0.0.1', debug=False, port=5001)


if __name__ == '__main__':
    main()
