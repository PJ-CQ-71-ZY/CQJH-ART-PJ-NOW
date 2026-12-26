import asyncio
import datetime as _dt
import os
import re
import time as _time
import sys as _sys
_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
_sys.path.insert(0, os.path.join(_REPO_ROOT, "libs"))
_sys.path.insert(0, os.path.join(_REPO_ROOT, "services", "tf_bridge"))
try:
    import cq_crypto as _cq_crypto
except Exception:
    _cq_crypto = None

import aiohttp
try:
    import psutil
except Exception:
    psutil = None

from astrbot.api.all import *


TEMP_PATH = os.path.abspath("data/temp")


def _norm_prompt(text: str) -> str:
    """规范化提示词：统一分隔符为英文逗号、压缩多余空格、去首尾逗号"""
    if not text:
        return ""
    t = str(text).replace("\u3000", " ")
    t = t.replace("，", ",").replace("、", ",").replace("；", ",").replace(";", ",")
    t = t.replace("－", "-").replace("—", "-").replace("−", "-")
    t = re.sub(r"\s*,\s*", ", ", t)
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"(,\s*)+", ", ", t)
    return t.strip(" ,")


def _norm_frag(text: str) -> str:
    """单个片段的规范化（同 _norm_prompt，用于比较）"""
    return _norm_prompt(text).strip()

# ===== 双类别（SD / COMFY）与质量排名（排名越靠前越强，仅在同一类别内比较）=====
CASE_NAMES = {1: "SD", 2: "COMFY", 3: "ANIMA", 4: "STYLE", 5: "KREA", 6: "FLUX3D", 7: "FLUX", 8: "DUSK",
              9: "REAL", 10: "VIDEO", 11: "MUSIC"}
# 取向（用于简介与列表分组）
CASE_ORIENT = {1: "二次元", 2: "二次元", 3: "二次元", 4: "二次元", 5: "二次元", 6: "写实", 7: "写实", 8: "二次元",
               9: "写实", 10: "视频", 11: "音乐"}

CASE_INTRO = {
# 类别简介（1-4 二次元向，5-7 写实向，8 二次元）
    1: "【二次元】AUTOMATIC1111 / Forge —— SDXL 生态，动漫模型最多、生态最全",
    2: "【二次元】ComfyUI —— SDXL 动漫底模，支持 Flux.2 / Qwen-Image / SD3.5 等新架构",
    3: "【二次元极强柔系风】ANIMA —— 暖光柔焦路线：鬼针草 V3.9 + 细节 LoRA + 暖色逆光/轻雾/柔焦（8 步，治愈系）",
    4: "【训练模型（仅号主可训练）】STYLE —— 号主自己训练的 SDXL 风格 LoRA；模型训练入口只对号主开放，其他人生成请用 1/2/3 类",
    5: "【二次元最强】KREA 白垩光 —— Krea-2 turbo + 白垩光长提示词 + sunsetblur/style_reference LoRA（8 步）",
    6: "【写实/3D】FLUX3D —— FLUX.1 fp8 + 3D LoRA（手办/潮玩质感）",
    7: "【写实】FLUX —— FLUX.1 FP8 + 超现实风格（写实/超现实，慢速高质）",
    8: "【二次元】DUSK 黄昏逆光（备用插件）—— 暖色夕阳/逆光/景深/光斑，实验性链路",
    9: "【现实/风景】REAL —— Krea2 + 写实/风景 LoRA 与增强链（写实增强 / 超分 / 重打光）",
    10: "【视频】VIDEO —— Wan2.2（5B/14B GGUF）与 LTX-Video，本地文生视频",
    11: "【音乐】MUSIC —— ACE-Step 1.5 文生音乐，ComfyUI 本地出 BGM",
}
# 用户可见编号 -> 内部编号（case 4 STYLE 已下线，后端数据保留）
CASE_DISPLAY_MAP = {1: 1, 2: 2, 3: 3, 4: 5, 5: 6, 6: 7, 7: 8}



_MODERN_ORDER = [
    "illustrious-xl", "waiillustrious", "noobai", "hassaku", "janku", "hoseki",
    "plantmilk", "animagine", "miaomiao", "ntr-mix", "nova", "bluepencil",
    "animij", "prefect", "sweet-mix", "ilustmix", "anima-turbo", "anima-base",
]

_LEGACY_SD_KEYS = (
    "v1-5", "sd15", "sd_1.5", "1.5", "anything", "counterfeit", "abyssorange",
    "dreamlike", "majicmix", "chilloutmix", "xxmix", "realisticvision", "revanimated",
    "protogen", "dreamshaper", "aam", "orange", "toonify", "western", "ghostmix",
)

_KREA_COMBOS = {
    "推荐组合1 · 二次元": "krea2_turbo_lora_rank_64_bf16.safetensors:0.25, Krea2_Beautiful.safetensors:1.2, Krea2_Hanaru.safetensors:0.5, z3zz4-k2-5_c1-st6000.safetensors:0.5, Detailer-KREA2.safetensors:0.5, Krea2_DetailDoF.safetensors:0.8, BreastSlider-KREA2-v2.safetensors:0.8, V67_Krea2_Aesthetic.safetensors:0.83",
    "推荐组合2 · 厚涂": "Beautiful_V2.safetensors:1.0, Krea2_Hanaru.safetensors:0.4, z3zz4-k2-5_c1-st6000.safetensors:0.4, Detailer-KREA2.safetensors:4.0, Krea2_DetailDoF.safetensors:0.4, BreastSlider-KREA2-v2.safetensors:0.8",
    "推荐组合3 · 电影光": "Krea2_Beautiful.safetensors:1.2, Krea2_CinematicLayout.safetensors:0.25, Krea2_DetailDoF.safetensors:1.2, Krea2_MangaTint_FilmBloom.safetensors:0.15, LightRays.safetensors:0.35, kms_in the dark_IL-000003.safetensors:0.35",
    "推荐组合4 · 写实风景": "Krea2_Beautiful.safetensors:0.8, Krea2_DetailDoF.safetensors:0.5, V67_Krea2_Aesthetic.safetensors:0.22",
}

_REAL_PRESETS = {
    "V67 Krea2 Aesthetic": "Krea2_Beautiful.safetensors:0.8, Krea2_DetailDoF.safetensors:0.5, V67_Krea2_Aesthetic.safetensors:0.22",
    "Fantastic Landscapes": "Krea2_Beautiful.safetensors:0.7, Krea2_DetailDoF.safetensors:0.5, Fantastic_Landscapes_Krea2.safetensors:0.5",
    "Vision Vanguard 24": "Krea2_Beautiful.safetensors:0.6, Krea2_CinematicLayout.safetensors:0.3, Vision_Vanguard_24_Krea2.safetensors:0.5",
    "超精细俯瞰风景": "Krea2_Beautiful.safetensors:0.8, Krea2_DetailDoF.safetensors:0.6, Krea2_Wide_Landscape.safetensors:0.55",
    "写实增强 (Impact)": "Krea2_Beautiful.safetensors:1.0, Krea2_DetailDoF.safetensors:1.0",
    "超分 (Ultimate)": "Krea2_Beautiful.safetensors:0.9, Krea2_DetailDoF.safetensors:0.9",
    "重打光 (IC-Light)": "Krea2_Beautiful.safetensors:0.9, Krea2_CinematicLayout.safetensors:0.35",
}

CASE_DISPLAY_OF = {v: k for k, v in CASE_DISPLAY_MAP.items()}

# 质量排名：同一类别内综合观感排序（1 最好），按子串匹配模型名
QUALITY_RANK = {
    # SD 类别（A1111，D 盘 models/Stable-diffusion）
    1: [
        "illustrious-xl-v2",     # 官方基座，质量标签响应最强
        "waiillustrious",        # WAI v17，出片稳定
        "hassaku",               # 明亮饱和、细节精致
        "janku",                 # Noob+Illustrious 混炼
        "hoseki",
        "plantmilk",
        "ntr-mix",
        "miaomiao-harem-v2",
        "miaomiao-harem-v1",
        "nova",                  # Nova Anime XL
        "noobai",                # 角色知识最强，易跑偏
        "bluepencil",            # 厚涂插画
        "animagine",
        "sweet-mix",
        "ilustmix",
        "pony-v6",
        "animij",
        "prefect-pony",
        "v1-5",                  # 老 SD1.5，垫底
    ],
    # COMFY 类别（ComfyUI，C 盘 AIModels\checkpoints）
    2: [
        "janku",                 # 综合最强
        "nova",                  # Nova Anime XL v19
        "hoseki",                # 质感细腻
        "plantmilk",             # 柔和插画氛围
        "ntr-mix",               # 风格辨识度高
        "animagine-xl-4.0-opt",  # 稳妥干净
        "miaomiao",              # 萌系柔和
        "ilustmix",
        "pony-v6",               # 需 score_9 语法
        "sweet-mix",
        "animij",
        "prefect-pony",
        "illustrious",
        "noobai",
    ],
    # ANIMA 类别（D 盘 AIModels\anima\diffusion_models）
    3: [
        "miaomiaoHarem_anima12",   # 素材同款底模（实测最佳）
        "anima-turbo-v1.2",
        "anima-aesthetic-v1.1",
        "anima-base-v1.0",
        "anima-preview3-base",
    ],
    # STYLE（case 4）：固定风格，无可选模型
    4: [],
    # KREA（case 5）：Krea-2 turbo 白垩光
    5: [
        "krea2_turbo_fp8_scaled",
    ],
    # FLUX3D 类别（case 6）：LoRA 列表
    6: [
        "canopus_pixar3d",
        "live3d",
        "blindbox_flux_v2",
    ],
    # FLUX 类别（case 7）：FLUX.1 fp8
    7: [
        "flux1-dev-fp8",
        "flux1-dev",
        "flux1-schnell",
    ],
    # DUSK（case 8）：固定风格
    8: [],
}

# case 4（3D 类别）每个 LoRA 的用途说明，显示在列表里
LORA_NOTES = {
    "krea2_beautiful":        "参考配方权重 1.0，画质增强",
    "krea2_naiwa":            "奶龙角色 LoRA，权重 1.0",
    "krea2_cinematiclayout":  "电影布局/构图，权重 0.9",
    "krea2_cgtexture":        "CG 材质与 3S 皮肤质感，权重 0.7",
    "krea2_detaildof":        "景深滑块，权重 1.5（数值越大虚化越强）",
    "canopus_pixar3d":        "Pixar 3D 卡通质感（FLUX 系）",
    "live3d":                 "实拍级 3D 风格（FLUX 系）",
    "blindbox_flux_v2":       "盲盒手办质感（FLUX 系）",
    "krea2_hanaru":           "画师 hanaru 风格，参考权重 0.4",
    "krea2_rell":             "画师 Rella 风格，参考权重 0.4",
    "z3zz4":                  "Z3ZZ4 风格，参考权重 0.4",
    "detailer":               "细节滑块（可叠加提升锐度），参考权重 0.5",
}

# ANIMA 风格锚定后缀（来自已验证的高质量样图，锁死画风稳定性）
STYLE_SUFFIX = (
    "masterpiece, best quality, very aesthetic, absurdres, "
    "detailed illustration, expressive brushwork, rich color grading, "
    "cinematic composition, detailed background, high detail"
)

DUSK_STYLE_SUFFIX = (
    "magic hour, warm sunset lighting, backlighting, rim light, golden hour glow, "
    "cinematic lighting, realistic depth of field, sun flare, film grain, "
    "soft natural light, sky with cool blue tint, floating dust particles, "
    "anime style, 2d illustration, soft shading, natural colors, detailed background, "
    "newest, absurdres, masterpiece, best quality, highly detailed"
)

KREA_STYLE_SUFFIX = (
    "editorial fashion photography, luxury commercial visual, dramatic studio lighting, "
    "ultra detailed texture, cinematic color grading, high contrast, crisp edges, 8k"
)

FLUX3D_STYLE_SUFFIX = (
    "3D render, Pixar style, octane render, cinematic warm backlight, volumetric god rays, shallow depth of field, macro photography, subsurface scattering, soft matte finish, hyperrealistic environment, high detail, 8k"
)

FLUX_STYLE_SUFFIX = (
    "surrealism, dreamlike atmosphere, ethereal lighting, hyperdetailed, "
    "cinematic composition, volumetric light, otherworldly, film grain"
)

ANIMA_STYLE_SUFFIX = (
    "anime style, 2d illustration, cel shading, soft sunlight, dappled light, vibrant colors, detailed background, newest, absurdres, detailed shading"
)

# 已知不可用模型（会出灰图/异常），不参与列表
BLOCKED_MODELS = {
    "anima-preview",
    "anima-preview2",
    "anima-preview3-base",
}

# 小于该体积视为「尚未下载完成」，不参与列表与评分
MIN_MODEL_BYTES = 3 * 1024 ** 3


@register("SDGen", "buding(AstrBot)", "Stable Diffusion图像生成器", "1.2.2")
class SDGenerator(Star):
    def __init__(self, context: Context, config: AstrBotConfig):
        super().__init__(context)
        self.config = config
        self.session = None
        # ===== 双类别支持 =====
        self.comfy_url = str(config.get("comfy_url", "http://127.0.0.1:8188")).rstrip("/")
        self.comfy_models_dir = config.get(
            "comfy_models_dir",
            r"C:\AIModels\checkpoints",
        )
        self.krea_models_dir = config.get(
            "krea_models_dir",
            r"D:\AIModels\krea\diffusion_models",
        )
        self.anima_models_dir = config.get(
            "anima_models_dir",
            r"D:\AIModels\anima\diffusion_models",
        )
        self.sd_models_dir = config.get(
            "sd_models_dir",
            r"D:\stablediffusion_2026Ver\sd_webui_cuda-licyk-windows-20261109\core\models\Stable-diffusion",
        )
        self.flux_models_dir = config.get(
            "flux_models_dir",
            r"D:\\AIModels\\flux",
        )
        self.flux_clip2 = config.get("flux_clip2", "clip_l.safetensors")
        self.flux_vae = config.get("flux_vae", "ae.safetensors")
        self.flux_guidance = float(config.get("flux_guidance", 3.5) or 3.5)
        self.flux_lora = config.get("flux_lora", "surreal.safetensors")
        self.flux_lora_strength = float(config.get("flux_lora_strength", 0.8) or 0.8)
        self.comfy_output_dir = config.get(
            "comfy_output_dir",
            r"C:\ComfyUI\ComfyUI_windows_portable\ComfyUI\output",
        )
        self.current_case = int(config.get("current_case", 1) or 1)
        self._validate_config()
        os.makedirs(TEMP_PATH, exist_ok=True)

        # 初始化并发控制
        self.active_tasks = 0
        self.max_concurrent_tasks = config.get("max_concurrent_tasks", 10)  # 设定最大并发数
        self.task_semaphore = asyncio.Semaphore(self.max_concurrent_tasks)

        # ---- 生成队列（QQ / TF 共用）----
        self._gen_queue: list = []
        self._queue_seq = 0
        # 客户端（APP/网页）可重排的生成队列
        self._client_queue: list = []
        self._client_seq = 0
        self._stop_ids: set = set()
        self._running_cmd: str = ""
        self._queue_policy = int(self.config.get("queue_policy", 1) or 1)
        self._queue_managers = list(self.config.get("queue_managers", []) or [])
        # ---- 本机桥接（TF 本地客户端）----
        self._bridge_task = None
        self._bridge_cmd_offset = 0
        self._bridge_out_seen = set()

        # 记录每个会话最近一次生成请求（供 /sd gen again 复用）
        self._last_gen: dict = {}
        # 记录最终送进模型的提示词（again 时直接复用，避免 LLM 重新扩写）
        self._last_final: dict = {}
        # 最近一次实际使用的参数（供 /sd random 回显）
        self._last_params: dict = {}

    @staticmethod
    def _select_prompt_option(group: dict, index_key: str, prefix: str, count: int = 4) -> str:
        """Select prompt by index with safe fallback."""
        index = group.get(index_key, 0)
        if not isinstance(index, int) or index < 0 or index >= count:
            index = 0
        return group.get(f"{prefix}{index}", "")

    @staticmethod
    def _compose_prompt(*segments: str) -> str:
        """Join non-empty prompt segments with commas."""
        return ",".join(segment for segment in segments if segment)

    def _validate_config(self):
        """配置验证"""
        self.config["webui_url"] = self.config["webui_url"].strip()
        if not self.config["webui_url"].startswith(("http://", "https://")):
            raise ValueError("WebUI地址必须以http://或https://开头")

        if self.config["webui_url"].endswith("/"):
            self.config["webui_url"] = self.config["webui_url"].rstrip("/")
            self.config.save_config()

    async def ensure_session(self):
        """确保会话连接"""
        if self.session is None or self.session.closed:
            self.session = aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(self.config.get("session_timeout_time", 120))
            )

    async def _fetch_webui_resource(self, resource_type: str) -> list:
        """从 WebUI API 获取指定类型的资源列表"""
        endpoint_map = {
            "model": "/sdapi/v1/sd-models",
            "embedding": "/sdapi/v1/embeddings",
            "lora": "/sdapi/v1/loras",
            "sampler": "/sdapi/v1/samplers",
            "upscaler": "/sdapi/v1/upscalers"
        }
        if resource_type not in endpoint_map:
            logger.error(f"无效的资源类型: {resource_type}")
            return []

        try:
            await self.ensure_session()
            async with self.session.get(f"{self.config['webui_url']}{endpoint_map[resource_type]}") as resp:
                if resp.status == 200:
                    resources = await resp.json()

                    # 按不同类型解析返回数据
                    if resource_type == "model":
                        resource_names = [r["model_name"] for r in resources if "model_name" in r]
                    elif resource_type == "embedding":
                        resource_names = list(resources.get('loaded', {}).keys())
                    elif resource_type == "lora":
                        resource_names = [r["name"] for r in resources if "name" in r]
                    elif resource_type == "sampler":
                        resource_names = [r["name"] for r in resources if "name" in r]
                    elif resource_type == "upscaler":
                        resource_names = [r["name"] for r in resources if "name" in r]

                    else:
                        resource_names = []

                    logger.debug(f"从 WebUI 获取到的{resource_type}资源: {resource_names}")
                    return resource_names
        except Exception as e:
            logger.error(f"获取 {resource_type} 类型资源失败: {e}")

        return []

    async def _get_sd_model_list(self):
        return await self._fetch_webui_resource("model")

    async def _get_embedding_list(self):
        return await self._fetch_webui_resource("embedding")

    async def _get_lora_list(self):
        return await self._fetch_webui_resource("lora")

    async def _get_sampler_list(self):
        """获取可用的采样器列表"""
        return await self._fetch_webui_resource("sampler")

    async def _get_upscaler_list(self):
        """获取可用的上采样算法列表"""
        return await self._fetch_webui_resource("upscaler")

    def _build_negative_prompt(self) -> str:
        """Assemble negative prompt from global and user presets."""
        global_group = self.config.get("global_prompt_group", {})
        user_negative_group = self.config["user_prompt_group"]["user_negative_prompt_group"]

        global_negative_prompt = (
            global_group.get("global_negative_prompt", "")
            if global_group.get("global_negative_prompt_switch", False)
            else ""
        )
        user_negative_prompt = self._select_prompt_option(
            user_negative_group, "user_negative_prompt_list", "user_negative_prompt"
        )
        return self._compose_prompt(global_negative_prompt, user_negative_prompt)

    def _quality_level(self) -> int:
        """SD 类别的画质档位（1-3）。COMFY/KREA 用独立配置，互不影响。"""
        try:
            case = int(getattr(self, "current_case", 1) or 1)
        except Exception:
            case = 1
        if case == 1:
            key = "quality_level_sd"
        elif case == 2:
            key = "quality_level_comfy"
        elif case == 3:
            key = "quality_level_krea"
        else:
            key = "quality_level_anima"
        raw = self.config.get(key, None)
        if raw is None:
            raw = self.config.get("quality_level", 2)
        try:
            lv = int(raw)
        except Exception:
            lv = 2
        return max(1, min(3, lv))

    async def _generate_payload(self, prompt: str, negative_extra: str = "") -> dict:
        """构建生成参数"""
        params = self.config["default_params"]
        negative_prompt = self._build_negative_prompt()
        negative_extra = (negative_extra or "").strip()
        if negative_extra:
            negative_prompt = f"{negative_prompt}, {negative_extra}".strip(", ")

        return {
            "prompt": prompt,
            "negative_prompt": negative_prompt,
            "width": params["width"],
            "height": params["height"],
            "steps": params["steps"],
            "sampler_name": params["sampler"],
            "cfg_scale": params["cfg_scale"],
            "batch_size": params["batch_size"],
            "n_iter": params["n_iter"],
            # 极限画质：高清修复（Hires fix）
            "enable_hr": self._quality_level() >= 2,
            # Lanczos 做 Hires 上采样：纯缩放、不联网下载也不加载外部模型
            # （R-ESRGAN 权重缺失时会卡在下载上），配合 0.55 重绘锐度最佳
            "hr_upscaler": "Lanczos",
            "hr_scale": 2.0 if self._quality_level() >= 3 else 1.5,
            "denoising_strength": 0.55,
            "hr_second_pass_steps": 25,
        }

    def _trans_prompt(self, prompt: str) -> str:
        """返回原始提示词（保留空格）"""
        return prompt

    @staticmethod
    def _extract_prompt_from_message(event: AstrMessageEvent, raw_prompt: str) -> str:
        """从原始消息还原提示词，避免参数解析截断空格"""
        full = (event.message_str or "").strip()
        base = (raw_prompt or "").strip()

        if not full:
            return base

        tokens = full.split()
        if tokens and tokens[0].lstrip("/") in ("sd",):
            tokens = tokens[1:]
        if tokens and tokens[0] == "gen":
            tokens = tokens[1:]

        fallback = " ".join(tokens).strip()
        return fallback or base

    def _build_positive_prompt(self, raw_prompt: str, generated_prompt: str) -> str:
        """Construct final positive prompt with global/user presets."""
        global_group = self.config.get("global_prompt_group", {})
        user_positive_group = self.config["user_prompt_group"]["user_positive_prompt_group"]

        global_positive_prompt = (
            global_group.get("global_positive_prompt", "")
            if global_group.get("global_positive_prompt_switch", False)
            else ""
        )
        add_global_first = global_group.get("positive_prompt_add_in_head_or_tail_switch", False)
        user_positive_prompt = self._select_prompt_option(
            user_positive_group, "user_positive_prompt_list", "user_positive_prompt"
        )

        base_prompt = (
            generated_prompt if self.config.get("enable_generate_prompt") and generated_prompt else self._trans_prompt(raw_prompt)
        )

        if add_global_first:
            return self._compose_prompt(global_positive_prompt, user_positive_prompt, base_prompt)
        return self._compose_prompt(base_prompt, global_positive_prompt, user_positive_prompt)

    async def _generate_prompt(self, prompt: str) -> str:
        provider = self.context.get_using_provider()
        if provider:
            prompt_guidelines = self.config["prompt_guidelines"]
            prompt_generate_text = (
                "请根据以下描述生成用于 Stable Diffusion WebUI 的英文提示词，"
                "请返回一条逗号分隔的 `prompt` 英文字符串，适用于 Stable Diffusion web UI，"
                "其中应包含主体、风格、光照、色彩等方面的描述，"
                "避免解释性文本，不需要 “prompt:” 等内容，不需要双引号包裹，"
                "直接返回 `prompt`，不要加任何额外说明。"
                f"{prompt_guidelines}\n"
                "描述："
            )

            response = await provider.text_chat(f"{prompt_generate_text} {prompt}", session_id=None)
            if response.completion_text:
                generated_prompt = re.sub(r"<think>[\s\S]*</think>", "", response.completion_text).strip()
                return generated_prompt

        return ""

    async def _call_sd_api(self, endpoint: str, payload: dict) -> dict:
        """通用API调用函数"""
        await self.ensure_session()
        try:
            async with self.session.post(
                    f"{self.config['webui_url']}{endpoint}",
                    json=payload
            ) as resp:
                if resp.status != 200:
                    error = await resp.text()
                    raise ConnectionError(f"API错误 ({resp.status}): {error}")
                return await resp.json()
        except aiohttp.ClientError as e:
            raise ConnectionError(f"连接失败: {str(e)}")

    async def _call_t2i_api(self, prompt: str, negative_extra: str = "") -> dict:
        """调用 Stable Diffusion 文生图 API"""
        await self.ensure_session()
        payload = await self._generate_payload(prompt, negative_extra)
        return await self._call_sd_api("/sdapi/v1/txt2img", payload)

    _SECTION_LABEL_RE = re.compile(
        r"(?P<pos>正向提示词|正面提示词|正向提示|正向|正面|positive\s*prompt|positive)"
        r"\s*[:：]"
        r"|(?P<neg>反向提示词|负面提示词|负向提示词|反向提示|反向|负面|负向|negative\s*prompt|negative)"
        r"\s*[:：]",
        re.IGNORECASE,
    )

    @classmethod
    def _parse_prompt_sections(cls, text: str):
        """解析带标签的提示词，如「正向提示词：雪夜街道，反向提示词：lowres」。

        兼容：正向/正面/正向提示词/positive/positive prompt、
              反向/负面/负向/反向提示词/negative/negative prompt；
        全角「：」与半角「:」都识别，标签顺序不限。
        没有标签时整段作为正向提示词（向后兼容）。
        """
        t = (text or "").strip()
        if not t:
            return "", ""

        marks = [
            (m.start(), m.end(), "pos" if m.group("pos") else "neg")
            for m in cls._SECTION_LABEL_RE.finditer(t)
        ]
        if not marks:
            return t, ""

        pos_parts, neg_parts = [], []
        head = t[: marks[0][0]].strip(" ，,、;；\n\t")
        if head:
            pos_parts.append(head)

        for idx, (_, end, kind) in enumerate(marks):
            stop = marks[idx + 1][0] if idx + 1 < len(marks) else len(t)
            chunk = t[end:stop].strip(" ，,、;；\n\t")
            if not chunk:
                continue
            (pos_parts if kind == "pos" else neg_parts).append(chunk)

        return ", ".join(pos_parts).strip(), ", ".join(neg_parts).strip()

    async def _apply_image_processing(self, image_origin: str) -> str:
        """统一处理高分辨率修复与超分辨率放大"""

        # 获取配置参数
        params = self.config["default_params"]
        upscale_factor = params["upscale_factor"] or "2"
        upscaler = params["upscaler"] or "未设置"

        # 根据配置构建payload
        payload = {
            "image": image_origin,
            "upscaling_resize": upscale_factor,  # 使用配置的放大倍数
            "upscaler_1": upscaler,  # 使用配置的上采样算法
            "resize_mode": 0,  # 标准缩放模式
            "show_extras_results": True,  # 显示额外结果
            "upscaling_resize_w": 1,  # 自动计算宽度
            "upscaling_resize_h": 1,  # 自动计算高度
            "upscaling_crop": False,  # 不裁剪图像
            "gfpgan_visibility": 0,  # 不使用人脸修复
            "codeformer_visibility": 0,  # 不使用CodeFormer修复
            "codeformer_weight": 0,  # 不使用CodeFormer权重
            "extras_upscaler_2_visibility": 0  # 不使用额外的上采样算法
        }

        resp = await self._call_sd_api("/sdapi/v1/extra-single-image", payload)
        return resp["image"]

    async def _set_model(self, model_name: str) -> bool:
        """设置图像生成模型，并存入 config"""
        try:
            async with self.session.post(
                    f"{self.config['webui_url']}/sdapi/v1/options",
                    json={"sd_model_checkpoint": model_name}
            ) as resp:
                if resp.status == 200:
                    self.config["base_model"] = model_name  # 存入 config
                    self.config.save_config()

                    logger.debug(f"模型已设置为: {model_name}")
                    return True
                else:
                    logger.error(f"设置模型失败 (状态码: {resp.status})")
                    return False
        except Exception as e:
            logger.error(f"设置模型异常: {e}")
            return False

    async def _check_webui_available(self) -> (bool, str):
        """服务状态检查"""
        try:
            await self.ensure_session()
            async with self.session.get(f"{self.config['webui_url']}/sdapi/v1/progress") as resp:
                if resp.status == 200:
                    return True, 0
                else:
                    logger.debug(f"⚠️ Stable diffusion Webui 返回值异常，状态码: {resp.status})")
                    return False, resp.status
        except Exception as e:
            logger.debug(f"❌ 测试连接 Stable diffusion Webui 失败，报错：{e}")
            return False, 0

    def _get_generation_params(self) -> str:
        """获取当前图像生成的参数"""
        global_positive_prompt_switch = self.config.get("global_prompt_group").get("global_positive_prompt_switch", False)  # 获取全局正面提示词开关状态
        global_negative_prompt_switch = self.config.get("global_prompt_group").get("global_negative_prompt_switch", False)  # 获取全局负面提示词开关状态
        global_positive_prompt = self.config.get("global_prompt_group").get("global_positive_prompt", "") # 获取全局正面提示词
        global_negative_prompt = self.config.get("global_prompt_group").get("global_negative_prompt", "")   #获取全局负面提示词

        params = self.config.get("default_params", {})
        width = params.get("width") or "未设置"
        height = params.get("height") or "未设置"
        steps = params.get("steps") or "未设置"
        sampler = params.get("sampler") or "未设置"
        cfg_scale = params.get("cfg_scale") or "未设置"
        batch_size = params.get("batch_size") or "未设置"
        n_iter = params.get("n_iter") or "未设置"

        base_model = self.config.get("base_model").strip() or "未设置"

        return (
            f"- 全局正面提示词: {'开启' if global_positive_prompt_switch else '关闭'}\n"
            f"- 全局正面提示词: {global_positive_prompt}\n"
            f"- 全局负面提示词: {'开启' if global_negative_prompt_switch else '关闭'}\n"
            f"- 全局负面提示词: {global_negative_prompt}\n"
            f"- 基础模型: {base_model}\n"
            f"- 图片尺寸: {width}x{height}\n"
            f"- 步数: {steps}\n"
            f"- 采样器: {sampler}\n"
            f"- CFG比例: {cfg_scale}\n"
            f"- 批数量: {batch_size}\n"
            f"- 迭代次数: {n_iter}"
        )

    def _get_upscale_params(self) -> str:
        """获取当前图像增强（超分辨率放大）参数"""
        params = self.config["default_params"]
        upscale_factor = params["upscale_factor"] or "2"
        upscaler = params["upscaler"] or "未设置"

        return (
            f"- 放大倍数: {upscale_factor}\n"
            f"- 上采样算法: {upscaler}"
        )

    @command_group("sd")
    def sd(self):
        pass

    @sd.command("check")    # 服务状态检查
    async def check(self, event: AstrMessageEvent):
        """服务状态检查"""
        try:
            webui_available, status = await self._check_webui_available()
            if webui_available:
                yield event.plain_result("✅ 同Webui连接正常")
            else:
                yield event.plain_result(f"❌ 同Webui无连接，请检查配置和Webui工作状态")
        except Exception as e:
            logger.error(f"❌ 检查可用性错误，报错{e}")
            yield event.plain_result("❌ 检查可用性错误，请检查日志")

    @sd.command("query")    # 查询出图进度，卡住自动中断
    async def query_progress(self, event: AstrMessageEvent):
        """查询当前出图进度；检测到卡住时自动发送中断"""
        logger.info("[/sd query] 命令已触发")
        try:
            await self.ensure_session()

            # 先看内部是否在生成（ANIMA/ComfyUI 路径不经过 A1111）
            st = getattr(self, "_gen_state", None)
            case = int(getattr(self, "current_case", 1) or 1)
            if case != 1:
                busy = False
                info = ""
                try:
                    async with self.session.get(
                        f"{self.comfy_url}/queue", timeout=10
                    ) as rq:
                        q = await rq.json()
                    run = q.get("queue_running") or []
                    pend = q.get("queue_pending") or []
                    if run or pend:
                        busy = True
                        info = f"ComfyUI 运行中 {len(run)} 个、排队 {len(pend)} 个"
                except Exception:
                    pass
                if st and (_time.time() - float(st.get("start") or 0)) < 1800:
                    busy = True
                elapsed = int(_time.time() - float((st or {}).get("start") or _time.time()))
                if busy:
                    yield event.plain_result(
                        f"⏳ 正在生成（{self._case_name(case)} · ComfyUI）\n"
                        f"   已运行 {elapsed} 秒" + (f"\n   {info}" if info else "")
                    )
                else:
                    yield event.plain_result("✅ 当前空闲，没有正在生成的任务")
                return

            url = self.config["webui_url"]
            async with self.session.get(
                f"{url}/sdapi/v1/progress?skip_current_image=true", timeout=10
            ) as resp:
                if resp.status != 200:
                    yield event.plain_result(f"❌ WebUI 返回异常（状态码 {resp.status}）")
                    return
                data = await resp.json()

            state = data.get("state") or {}
            job = state.get("job") or ""
            progress = float(data.get("progress") or 0)
            step = state.get("sampling_step") or 0
            steps = state.get("sampling_steps") or 0
            eta = float(data.get("eta_relative") or 0)
            jts = str(state.get("job_timestamp") or "")

            if not job or progress <= 0.001:
                self._progress_watch = None
                yield event.plain_result("✅ 当前空闲，没有正在生成的任务")
                return

            # 计算任务已运行时长
            age = None
            if len(jts) == 14 and jts.isdigit():
                try:
                    started = _dt.datetime.strptime(jts, "%Y%m%d%H%M%S")
                    age = (_dt.datetime.now() - started).total_seconds()
                except Exception:
                    age = None

            # 卡住判定：同一任务同一步数 60 秒无推进，或运行超过 240 秒仍未完成
            now = _time.monotonic()
            watch = getattr(self, "_progress_watch", None)
            stalled = False
            if watch and watch.get("job") == jts and watch.get("step") == step:
                if now - watch.get("at", now) >= 60:
                    stalled = True
            else:
                self._progress_watch = {"job": jts, "step": step, "at": now}
            too_long = age is not None and age >= 240 and progress < 0.999
            stuck = stalled or too_long

            msg = (
                f"🖌️ 生成中：{progress * 100:.1f}%（{step}/{steps} 步）\n"
                f"- 预计剩余：{eta:.0f} 秒"
            )
            if age is not None:
                msg += f"\n- 已运行：{age:.0f} 秒"

            if stuck:
                ok = False
                try:
                    async with self.session.post(
                        f"{url}/sdapi/v1/interrupt", timeout=10
                    ) as ir:
                        ok = ir.status == 200
                except Exception as e:
                    logger.error(f"发送中断请求失败: {e}")
                self._progress_watch = None
                reason = "步数长时间未推进" if stalled else "耗时异常"
                msg += f"\n\n⚠️ 检测到进度卡住（{reason}），已发送中断指令"
                msg += "。若进度仍不动，请重启 SD WebUI。" if ok else "，但中断请求失败，请重启 SD WebUI。"
                logger.warning(f"SD 进度疑似卡住，已中断：{data}")
            else:
                msg += "\n\n进度正常。"

            yield event.plain_result(msg)
        except Exception as e:
            logger.error(f"查询进度失败: {e}")
            yield event.plain_result("❌ 查询进度失败，请检查 WebUI 是否运行")

    async def _run_generate_image(
        self,
        event: AstrMessageEvent,
        prompt: str,
        allow_generate_prompt: bool,
        allow_extract_prompt: bool,
        forced_positive: str | None = None,
        forced_negative: str | None = None,
    ):
        """统一入口：登记队列 -> 执行 -> 出队"""
        entry = await self._queue_begin(event, prompt)
        try:
            async for _r in self._run_generate_image_impl(
                event,
                prompt,
                allow_generate_prompt,
                allow_extract_prompt,
                forced_positive=forced_positive,
                forced_negative=forced_negative,
            ):
                yield _r
        finally:
            self._queue_end(entry)

    def _audit_qq(self, prompt: str = "", event=None):
        """QQ / TF 渠道的生成记入桥接审计（IP 栏用 UID:发送者UID）"""
        import json as _j
        import urllib.request as _u
        try:
            tok = ""
            try:
                with open(os.path.join(r"D:\LongJiang\state", "bridge_token.txt"), encoding="utf-8") as f:
                    tok = f.read().strip()
            except Exception:
                pass
            _uid = ""
            try:
                if event is not None:
                    _uid = str(event.get_sender_id() or "")
            except Exception:
                _uid = ""
            _ip = ("UID:" + _uid) if _uid else "UID:unknown"
            data = _j.dumps({"user": "龙江-QQ", "kind": "文生图", "ip": _ip,
                              "prompt": str(prompt)[:200]}).encode()
            req = _u.Request("http://127.0.0.1:1211/audit_add", data=data,
                             headers={"Content-Type": "application/json", "X-Bot-Token": tok})
            _u.urlopen(req, timeout=3).read()
        except Exception:
            pass

    async def _run_generate_image_impl(
        self,
        event: AstrMessageEvent,


        prompt: str,
        allow_generate_prompt: bool,
        allow_extract_prompt: bool,
        forced_positive: str | None = None,
        forced_negative: str | None = None,
    ):
        """Shared image generation logic for command/tool callers."""
        try:
            if type(event).__name__ != "_BridgeGenEvent":
                self._audit_qq(prompt, event)
        except Exception:
            pass
        async with self.task_semaphore:
            self.active_tasks += 1
            try:
                # 类别隔离：只有 SD 类别（A1111）已接入出图
                cur_case = int(getattr(self, "current_case", 1) or 1)

                if forced_positive:
                    # /sd gen again：直接复用缓存的提示词（不再过 LLM）
                    # 但 /sd add / /sd de 的片段要按当前配置重新应用一次
                    positive_prompt = self._apply_prompt_fragments(forced_positive)
                    inline_negative = self._apply_negative_fragments(forced_negative or "")
                    try:
                        self._last_final[event.unified_msg_origin] = {
                            "positive": positive_prompt,
                            "negative": inline_negative or "",
                        }
                    except Exception:
                        pass
                    prompt = "again"
                    generated_prompt = ""
                    logger.info(f"[/sd gen again] 复用最终提示词: {positive_prompt[:80]}")
                    verbose = self.config["verbose"]
                    if verbose:
                        yield event.plain_result("🔁 复用上一张的提示词（不再经过 LLM 改写）")
                else:
                    if allow_extract_prompt:
                        prompt = self._extract_prompt_from_message(event, prompt)
                    else:
                        prompt = (prompt or "").strip()

                    # 支持「正向提示词：…，反向提示词：…」这类带标签写法
                    prompt, inline_negative = self._parse_prompt_sections(prompt)

                if not prompt:
                    yield event.plain_result("⚠️ 需要提供提示词")
                    return
                if (not forced_positive) and prompt.strip().lower() in ("again", "random", "query", "gen", "help",
                                              "model", "select", "queue", "add", "de"):
                    yield event.plain_result("⚠️ 这不是提示词，请描述你想画的画面")
                    return
                # 检查 webui 可用性（仅 A1111 类别的硬依赖；ComfyUI 类别不检查）
                _case_now = int(getattr(self, "current_case", 1) or 1)
                if _case_now not in (3, 4, 5):
                    if not (await self._check_webui_available())[0]:
                        yield event.plain_result("⚠️ 同webui无连接，目前无法生成图片！")
                        return

                verbose = self.config["verbose"]
                if verbose:
                    yield event.plain_result("🖌️ 生成图像阶段，这可能需要一段时间...")

                # 生成正面提示词（again 时跳过，直接用缓存值）
                if not forced_positive:
                    generated_prompt = ""
                    _krea_auto_llm = (
                        bool(self.config.get("krea_auto_llm", True))
                        and int(getattr(self, "current_case", 1) or 1) == 5
                    )
                    if allow_generate_prompt and (
                        self.config.get("enable_generate_prompt") or _krea_auto_llm
                    ):
                        generated_prompt = await self._generate_prompt(prompt)
                        logger.debug(f"LLM generated prompt: {generated_prompt}")
                    positive_prompt = self._build_positive_prompt(prompt, generated_prompt)
                    # 缓存最终提示词，供 /sd gen again 原样复用
                    try:
                        self._last_final[event.unified_msg_origin] = {
                            "positive": positive_prompt,
                            "negative": inline_negative or "",
                        }
                    except Exception:
                        pass

                #输出正面提示词
                if self.config.get("enable_show_positive_prompt", False):
                    yield event.plain_result(f"正面提示词：{positive_prompt}")
                if inline_negative and verbose:
                    yield event.plain_result(f"反向提示词（本次追加）：{inline_negative}")

                # ===== KREA / ANIMA / STYLE 走 ComfyUI =====
                if cur_case in (3, 4, 5, 9):
                    async for _r in self._run_comfy_generate(
                        event, cur_case, positive_prompt, inline_negative, verbose
                    ):
                        yield _r
                    return

                # 生成图像
                positive_prompt = _norm_prompt(self._apply_prompt_fragments(positive_prompt))
                inline_negative = _norm_prompt(inline_negative)
                logger.info(f"[最终提示词] {positive_prompt}")
                self._gen_state = {"case": 1, "engine": "A1111", "start": _time.time()}
                try:
                    _dp = self.config.get("default_params", {}) or {}
                    self._last_params[event.unified_msg_origin] = {
                        "类别": self._case_name(1),
                        "模型": self.config.get("base_model") or "?",
                        "尺寸": f"{_dp.get('width')}x{_dp.get('height')}",
                        "步数": _dp.get("steps"),
                        "CFG": _dp.get("cfg_scale"),
                        "档位": await self._get_quality_level_for_case(1),
                        "LoRA": "见 /sd lora",
                        "采样器": _dp.get("sampler_name", "?"),
                        "提示词": positive_prompt,
                    }
                except Exception:
                    pass
                _cpu_h = self._start_cpu_reporter(event)
                try:
                    inline_negative = self._apply_negative_fragments(inline_negative)
                    response = await self._call_t2i_api(positive_prompt, inline_negative)
                finally:
                    await self._stop_cpu_reporter(_cpu_h)
                if not response.get("images"):
                    raise ValueError("API返回数据异常：生成图像失败")

                images = response["images"]

                if len(images) == 1:

                    image_data = response["images"][0]

                    image_bytes = base64.b64decode(image_data)
                    image = base64.b64encode(image_bytes).decode("utf-8")

                    # 图像处理
                    if self.config.get("enable_upscale"):
                        if verbose:
                            yield event.plain_result("🖼️ 处理图像阶段，即将结束...")
                        image = await self._apply_image_processing(image)

                    yield event.chain_result([Image.fromBase64(image)])
                else:
                    chain = []

                    if self.config.get("enable_upscale") and verbose:
                        yield event.plain_result("🖼️ 处理图像阶段，即将结束...")

                    for image_data in images:
                        image_bytes = base64.b64decode(image_data)
                        image = base64.b64encode(image_bytes).decode("utf-8")

                        # 图像处理
                        if self.config.get("enable_upscale"):
                            image = await self._apply_image_processing(image)

                        # 添加到链对象
                        chain.append(Image.fromBase64(image))

                    # 将链式结果发送给事件
                    yield event.chain_result(chain)

                if verbose:
                    yield event.plain_result("✅ 图像生成成功")

            except ValueError as e:
                # 针对API返回异常的处理
                logger.error(f"API返回数据异常: {e}")
                yield event.plain_result(f"❌ 图像生成失败: 参数异常，API调用失败")

            except ConnectionError as e:
                # 网络连接错误处理
                logger.error(f"网络连接失败: {e}")
                yield event.plain_result("⚠️ 生成失败! 请检查网络连接和WebUI服务是否运行正常")

            except TimeoutError as e:
                # 处理超时错误
                logger.error(f"请求超时: {e}")
                yield event.plain_result("⚠️ 请求超时，请稍后再试")

            except Exception as e:
                # 捕获所有其他异常
                logger.error(f"生成图像时发生其他错误: {e}")
                yield event.plain_result(f"❌ 图像生成失败: 发生其他错误，请检查日志")
            finally:
                self.active_tasks -= 1

    # ================= /sd random：自由发挥 =================
    # 已按需求清空：所有类别不再有内置随机少女文案，随机时自由发挥
    RANDOM_FALLBACKS = []

    async def _random_prompt(self) -> str:
        """随机文案：只读配置；空则返回空串（由调用方决定自由发挥）"""
        try:
            v = str(self.config.get("random_prompt") or "").strip()
            return v
        except Exception:
            return ""

    @sd.command("style")  # 第3类（ANIMA）风格 LoRA 切换
    async def anima_style(self, event: AstrMessageEvent, arg: str = ""):
        """切换 ANIMA 风格 LoRA：/sd style v39 | v40 | none"""
        try:
            a = (arg or "").strip().lower()
            cur = str(self.config.get("anima_style_lora") or "无").strip()
            if a in ("v39", "3.9", "v3.9"):
                self.config["anima_style_lora"] = "chen-bin_V3.9.safetensors"
            elif a in ("v40", "4.0", "v4.0"):
                self.config["anima_style_lora"] = "chen-bin_v4.0.safetensors"
            elif a in ("none", "off", "无", "关"):
                self.config["anima_style_lora"] = ""
            elif not a:
                yield event.plain_result(
                    f"当前 ANIMA 风格 LoRA：{cur}\n"
                    "· /sd style v39  —— 鬼针草 V3.9（素材原版）\n"
                    "· /sd style v40  —— 鬼针草 V4.0（新版）\n"
                    "· /sd style none —— 不带风格 LoRA"
                )
                return
            else:
                yield event.plain_result("用法：/sd style v39 | v40 | none")
                return
            try:
                self.config.save_config()
            except Exception:
                pass
            now = str(self.config.get("anima_style_lora") or "无")
            yield event.plain_result(f"✅ ANIMA 风格 LoRA 已切换：{now or '无'}")
        except Exception as e:
            logger.error(f"/sd style 失败: {e}")
            yield event.plain_result("❌ 切换失败，请检查日志")

    @sd.command("dusk")  # 第4类特效强度切换
    async def dusk_mode(self, event: AstrMessageEvent, arg: str = ""):
        """切换第 8 类（DUSK）的特效链路：/sd dusk gentle | /sd dusk full"""
        try:
            a = (arg or "").strip().lower()
            cur = str(self.config.get("dusk_fx_level") or "gentle").lower()
            if a in ("full", "all", "全部", "拉满"):
                self.config["dusk_fx_level"] = "full"
            elif a in ("gentle", "soft", "自然", "克制"):
                self.config["dusk_fx_level"] = "gentle"
            elif not a:
                yield event.plain_result(
                    f"当前特效链路：{cur}\n"
                    "· /sd dusk gentle —— 自然克制（默认，主体清晰）\n"
                    "· /sd dusk full   —— 全部插件拉满（bloom/halation/色散/猫眼，强氛围）"
                )
                return
            else:
                yield event.plain_result("用法：/sd dusk gentle 或 /sd dusk full")
                return
            try:
                self.config.save_config()
            except Exception:
                pass
            now = str(self.config.get("dusk_fx_level") or "gentle")
            desc = ("自然克制：轻虚化 + 微光晕" if now == "gentle"
                    else "全部拉满：强 bloom + halation + 色散 + 猫眼光斑")
            yield event.plain_result(f"✅ 第 4 类特效已切到 {now}（{desc}）")
        except Exception as e:
            logger.error(f"/sd dusk 失败: {e}")
            yield event.plain_result("❌ 切换失败，请检查日志")

    @sd.command("seed")  # 固定种子，便于稳定复现
    async def set_seed(self, event: AstrMessageEvent, seed: int = 0):
        """用法：/sd seed 123456789 固定种子；/sd seed 0 恢复随机"""
        try:
            if seed < 0 or seed > 2147483647:
                yield event.plain_result("⚠️ 种子范围是 0 ~ 2147483647（0 = 随机）")
                return
            self.config["global_seed"] = seed
            try:
                self.config["default_params"]["seed"] = seed
            except Exception:
                pass
            self.config.save_config()
            if seed == 0:
                yield event.plain_result("🎲 已恢复随机种子（每次出图都不同）")
            else:
                yield event.plain_result(
                    f"🔒 种子已固定为 {seed}\n"
                    "同样的提示词+尺寸+模型会得到几乎相同的图；\n"
                    "想微调构图就换种子：/sd seed 换一个数字"
                )
        except Exception as e:
            logger.error(f"设置种子失败: {e}")
            yield event.plain_result("❌ 设置种子失败，请检查日志")

    # ================= /sd i2i：图生图 =================
    async def _comfy_upload_image(self, path: str) -> str:
        """把本地图片上传到 ComfyUI 的 input 目录，返回可用于 LoadImage 的名字"""
        import os as _os
        await self.ensure_session()
        name = "sdgen_i2i_" + _os.path.basename(path)
        try:
            with open(path, "rb") as f:
                data = f.read()
            form = aiohttp.FormData()
            form.add_field("image", data, filename=name, content_type="image/png")
            form.add_field("overwrite", "true")
            async with self.session.post(f"{self.comfy_url}/upload/image", data=form) as resp:
                if resp.status != 200:
                    txt = await resp.text()
                    raise ValueError(f"上传失败 HTTP {resp.status}: {txt[:200]}")
                j = await resp.json()
                sub = j.get("subfolder") or ""
                nm = j.get("name") or name
                return f"{sub}/{nm}" if sub else nm
        except Exception as e:
            logger.error(f"[图生图] 上传 ComfyUI 失败: {e}")
            raise

    async def _comfy_img2img(self, image_path: str, positive: str, negative: str,
                             steps: int, cfg: float, denoise: float, seed: int,
                             width: int = 0, height: int = 0) -> str | None:
        """通用 ComfyUI 图生图，按当前类别自动选工作流"""
        case = int(getattr(self, "current_case", 3) or 3)
        prof = self._comfy_profile(case)
        up_name = await self._comfy_upload_image(image_path)
        if int(width or 0) <= 0 or int(height or 0) <= 0:
            try:
                from PIL import Image as _PIL
                _im = _PIL.open(image_path)
                width = max(64, (_im.width // 8) * 8)
                height = max(64, (_im.height // 8) * 8)
            except Exception:
                width, height = prof.get("base_w", 1024), prof.get("base_h", 1024)
        width = max(64, int(width) // 8 * 8)
        height = max(64, int(height) // 8 * 8)

        wf = {"1": {"class_type": "LoadImage", "inputs": {"image": up_name}}}
        wf["900"] = {"class_type": "ImageScale", "inputs": {
            "image": ["1", 0], "upscale_method": "lanczos",
            "width": width, "height": height, "crop": "disabled"}}
        n = 2
        model_src = None
        vae_src = None
        clip_ref = None
        use_flux_guidance = False

        if prof.get("is_sdxl_ckpt") or prof.get("is_flux_ckpt"):
            wf["2"] = {"class_type": "CheckpointLoaderSimple",
                       "inputs": {"ckpt_name": prof.get("ckpt") or "flux1-dev-fp8.safetensors"}}
            model_src = ["2", 0]
            vae_src = ["2", 2]
            clip_ref = ["2", 1]
            use_flux_guidance = bool(prof.get("is_flux_ckpt"))
            n = 3
        else:
            if prof.get("is_krea3d"):
                wf["2"] = {"class_type": "UNETLoader",
                           "inputs": {"unet_name": str(prof.get("unet") or prof.get("ckpt") or ""), "weight_dtype": "default"}}
                wf["3"] = {"class_type": "CLIPLoader",
                           "inputs": {"clip_name": prof["clip"], "type": prof["clip_type"]}}
                wf["4"] = {"class_type": "VAELoader", "inputs": {"vae_name": prof["vae"]}}
            else:
                wf["2"] = {"class_type": "UNETLoader",
                           "inputs": {"unet_name": prof.get("unet") or "anima-turbo-v1.2.safetensors",
                                      "weight_dtype": "default"}}
                wf["3"] = {"class_type": "CLIPLoader",
                           "inputs": {"clip_name": prof.get("clip") or "qwen_3_06b_base.safetensors",
                                      "type": prof.get("clip_type") or "flux2"}}
                wf["4"] = {"class_type": "VAELoader",
                           "inputs": {"vae_name": prof.get("vae") or "qwen_image_vae.safetensors"}}
            model_src = ["2", 0]
            vae_src = ["4", 0]
            clip_ref = ["3", 0]
            n = 5

        # LoRA 链
        _stage = 50
        for _item in (prof.get("loras") or []):
            try:
                _ln, _lw = _item[0], float(_item[1])
            except Exception:
                continue
            wf[str(_stage)] = {"class_type": "LoraLoaderModelOnly",
                               "inputs": {"model": model_src, "lora_name": str(_ln).strip(),
                                          "strength_model": _lw}}
            model_src = [str(_stage), 0]
            _stage += 1

        # 文字编码
        wf[str(n)] = {"class_type": "CLIPTextEncode",
                      "inputs": {"text": positive, "clip": clip_ref}}
        pos_id = str(n)
        n += 1
        if use_flux_guidance:
            wf[str(n)] = {"class_type": "FluxGuidance",
                          "inputs": {"conditioning": [pos_id, 0],
                                     "guidance": float(prof.get("guidance") or 3.5)}}
            pos_id = str(n)
            n += 1
            wf[str(n)] = {"class_type": "ConditioningZeroOut",
                          "inputs": {"conditioning": [pos_id, 0]}}
            neg_id = str(n)
            n += 1
        else:
            wf[str(n)] = {"class_type": "CLIPTextEncode",
                          "inputs": {"text": negative or "", "clip": clip_ref}}
            neg_id = str(n)
            n += 1

        # DUSK 图生图：可选 ControlNet Depth 锁构图（用输入图的深度图做提示）
        if prof.get("is_dusk") and self.config.get("dusk_use_controlnet", True):
            wf[str(n)] = {"class_type": "DownloadAndLoadDepthAnythingV2Model",
                          "inputs": {"model": self.config.get("dusk_depth_model")
                                     or "depth_anything_v2_vitl_fp32.safetensors",
                                     "precision": "auto"}}
            _dm = str(n)
            n += 1
            wf[str(n)] = {"class_type": "DepthAnything_V2",
                          "inputs": {"da_model": [_dm, 0], "images": ["900", 0]}}
            _hint = str(n)
            n += 1
            wf[str(n)] = {"class_type": "ControlNetLoader",
                          "inputs": {"control_net_name": self.config.get("dusk_controlnet")
                                     or "controlnet-depth-sdxl-1.0-fp16.safetensors"}}
            _cn = str(n)
            n += 1
            wf[str(n)] = {"class_type": "ControlNetApplyAdvanced", "inputs": {
                "positive": [pos_id, 0], "negative": [neg_id, 0],
                "control_net": [_cn, 0], "image": [_hint, 0],
                "strength": float(self.config.get("dusk_controlnet_strength", 0.6) or 0.6),
                "start_percent": 0.0, "end_percent": 1.0}}
            pos_id = [str(n), 0]
            neg_id = [str(n), 1]
            n += 1

        # VAEEncode 原图 -> 潜空间
        wf[str(n)] = {"class_type": "VAEEncode",
                      "inputs": {"pixels": ["900", 0], "vae": vae_src}}
        enc_id = str(n)
        n += 1

        wf[str(n)] = {"class_type": "KSampler", "inputs": {
            "model": model_src, "positive": [pos_id, 0], "negative": [neg_id, 0],
            "latent_image": [enc_id, 0], "seed": seed, "steps": steps, "cfg": cfg,
            "sampler_name": "er_sde" if prof.get("is_krea3d") else
                            ("dpmpp_2m" if prof.get("is_sdxl_ckpt") else "euler"),
            "scheduler": "karras" if prof.get("is_sdxl_ckpt") else "simple",
            "denoise": denoise}}
        ks_id = str(n)
        n += 1
        wf[str(n)] = {"class_type": "VAEDecode", "inputs": {"samples": [ks_id, 0], "vae": vae_src}}
        dec_id = str(n)
        n += 1
        wf[str(n)] = {"class_type": "SaveImage",
                      "inputs": {"images": [dec_id, 0], "filename_prefix": "%year%-%month%-%day%/sdgen_i2i"}}

        return await self._comfy_submit(wf)

    @sd.command("i2i")  # 图生图
    async def img2img(self, event: AstrMessageEvent, arg: str = ""):
        """图生图：/sd i2i [强度] <提示词>（在消息里附带图片）"""
        try:
            a = (arg or "").strip()
            denoise = 0.55
            m = re.match(r"^(0\.\d+|1\.0|0\.[0-9]+)\s+(.*)$", a)
            if m and 0.05 <= float(m.group(1)) <= 0.95:
                denoise = float(m.group(1))
                a = m.group(2).strip()
            elif a:
                try:
                    if 0.05 <= float(a) <= 0.95:
                        denoise = float(a)
                        a = ""
                except Exception:
                    pass

            img_comp = None
            try:
                msgs = list(event.message_obj.message or [])
                # 先找本条消息里的图
                for comp in msgs:
                    if comp.__class__.__name__ == "Image":
                        img_comp = comp
                        break
                # 再找"引用回复"里带的图
                if img_comp is None:
                    for comp in msgs:
                        if comp.__class__.__name__ == "Reply":
                            for sub in (getattr(comp, "chain", None) or []):
                                if sub.__class__.__name__ == "Image":
                                    img_comp = sub
                                    break
                        if img_comp is not None:
                            break
            except Exception:
                pass
            if not img_comp:
                yield event.plain_result(
                    "🖼 图生图用法：\n"
                    "/sd i2i <提示词>　（把图片和命令一起发）\n"
                    "/sd i2i 0.6 <提示词>　（第一个数字是重绘强度 0.05~0.95）\n"
                    "强度说明（默认 0.55）：\n"
                    "  0.15–0.30　几乎不动，只微调细节/光线\n"
                    "  0.35–0.50　换风格/换光照，结构基本保留（最常用）\n"
                    "  0.55–0.70　明显改动，构图会变\n"
                    "  0.75–0.95　几乎完全重画，只留一点点轮廓"
                )
                return

            path = await img_comp.convert_to_file_path()

            case = int(getattr(self, "current_case", 3) or 3)
            lv = await self._get_quality_level_for_case(case)
            try:
                gs = int(self.config.get("global_steps") or 0)
            except Exception:
                gs = 0

            positive = a
            suffix = ""
            if case == 5:
                suffix = self._suffix_cfg("krea_style_suffix", KREA_STYLE_SUFFIX)
            elif case == 3:
                suffix = self._suffix_cfg("anima_style_suffix", ANIMA_STYLE_SUFFIX)
            elif case == 8:
                suffix = self._suffix_cfg("dusk_style_suffix", DUSK_STYLE_SUFFIX)
            elif case == 6:
                suffix = self._suffix_cfg("flux3d_style_suffix", FLUX3D_STYLE_SUFFIX)
            elif case == 7:
                suffix = self._suffix_cfg("flux_style_suffix", FLUX_STYLE_SUFFIX)
            if suffix:
                positive = (positive.rstrip(", ") + ", " + suffix).strip(", ") if positive else suffix
            positive = self._apply_prompt_fragments(positive)
            negative = "lowres, worst quality, blurry, watermark, text, extra fingers, deformed hands"

            if case == 5:
                steps = gs or (8 if lv == 1 else 10)
                cfg = 1.0
            elif case == 1:
                steps = gs or {1: 20, 2: 25, 3: 30, 4: 35, 5: 40}.get(lv, 25)
                cfg = 6.5
            elif case == 2:
                steps = gs or {1: 20, 2: 25, 3: 30, 4: 35, 5: 40}.get(lv, 25)
                cfg = 6.5
            elif case == 8:
                steps = gs or {1: 24, 2: 30, 3: 36}.get(lv, 30)
                cfg = 6.0
            elif case == 4:
                steps = gs or {1: 20, 2: 25, 3: 30}.get(lv, 25)
                cfg = 6.0
            elif case == 6:
                steps = gs or {1: 16, 2: 22, 3: 28}.get(lv, 22)
                cfg = 1.0
            elif case == 7:
                steps = gs or {1: 16, 2: 20, 3: 25}.get(lv, 20)
                cfg = 1.0
            else:
                steps = gs or (6 if lv == 1 else 8)
                cfg = 1.0

            try:
                seed = int(self.config.get("global_seed") or 0)
            except Exception:
                seed = 0
            if seed <= 0:
                seed = int(_time.time() * 1000) % 1000000000

            yield event.plain_result(
                f"🖼 图生图：{self._case_name(case)} / 强度 {denoise:.2f} / {steps} 步"
            )
            t0 = _time.time()
            try:
                if case == 1:
                    out = await self._sd_img2img_api(path, positive, negative, steps, cfg, denoise)
                else:
                    ok, why = await self._ensure_comfy_running()
                    if not ok:
                        yield event.plain_result(f"❌ {why}")
                        return
                    out = await self._comfy_img2img(path, positive, negative, steps, cfg, denoise, seed)
            except Exception as e:
                logger.error(f"[图生图] 失败: {e}")
                yield event.plain_result(f"❌ 图生图失败：{e}")
                return

            if not out:
                yield event.plain_result("❌ 图生图没有产出图片，请检查日志")
                return
            yield event.plain_result(f"✅ 图生图完成（{_time.time()-t0:.0f}s）")
            try:
                with open(out, "rb") as f:
                    import base64 as _b64
                    yield event.chain_result([Image.fromBase64(_b64.b64encode(f.read()).decode())])
            except Exception as e:
                logger.error(f"[图生图] 发送失败: {e}")
                yield event.plain_result("❌ 图片发送失败")
        except Exception as e:
            logger.error(f"/sd i2i 失败: {e}")
            yield event.plain_result(f"❌ 图生图失败: {e}")

    async def _sd_img2img_api(self, image_path: str, positive: str, negative: str,
                              steps: int, cfg: float, denoise: float) -> str | None:
        """A1111 图生图：返回本地临时文件路径"""
        import base64 as _b64
        import tempfile
        dp = self.config.get("default_params", {}) or {}
        await self.ensure_session()
        with open(image_path, "rb") as f:
            b64 = _b64.b64encode(f.read()).decode()
        payload = {
            "init_images": [b64],
            "prompt": positive,
            "negative_prompt": negative or (dp.get("negative_prompt") or ""),
            "steps": steps,
            "cfg_scale": cfg,
            "denoising_strength": denoise,
            "sampler_name": dp.get("sampler_name", "DPM++ 2M"),
            "width": dp.get("width"),
            "height": dp.get("height"),
        }
        url = str(self.config.get("webui_url") or "http://127.0.0.1:7860").rstrip("/")
        async with self.session.post(f"{url}/sdapi/v1/img2img", json=payload, timeout=600) as resp:
            if resp.status != 200:
                txt = await resp.text()
                raise ValueError(f"A1111 返回 {resp.status}: {txt[:200]}")
            j = await resp.json()
        imgs = j.get("images") or []
        if not imgs:
            return None
        raw = imgs[0].split(",", 1)[-1]
        out = os.path.join(tempfile.gettempdir(), f"sdgen_i2i_{int(_time.time())}.png")
        with open(out, "wb") as f:
            f.write(_b64.b64decode(raw))
        return out

    @sd.command("random")  # 自由发挥：随机提示词出图，不换模型
    async def random_image(self, event: AstrMessageEvent):
        """随机提示词出图（固定当前模型与参数），出图后回显参数"""
        try:
            prompt = await self._random_prompt()
            if not prompt:
                # 所有类别 random 已清空：不给任何角色/场景限定，完全自由发挥
                prompt = "freeform composition"
                yield event.plain_result("🎲 自由发挥：当前类别未设置随机文案，交给模型自己发挥")
            else:
                yield event.plain_result(f"🎲 自由发挥：\n{prompt}")

            async for result in self._run_generate_image(
                event, prompt,
                allow_generate_prompt=False,
                allow_extract_prompt=False,
            ):
                yield result

            # 出图后回显参数（类别/模型带编号）
            info = getattr(self, "_last_params", {}).get(event.unified_msg_origin) or {}
            if info:
                case_no = int(getattr(self, "current_case", 1) or 1)
                lines = ["", "⚙️ 本次参数："]
                lines.append(f"· 类别：{case_no}（{self._case_name(case_no)}）")

                mname = str(info.get("模型") or "?")
                idx = 0
                try:
                    models = self._ranked_models(await self._list_models_by_case(case_no))
                    stem = self._model_stem(mname).lower()
                    for i, m in enumerate(models, 1):
                        if self._model_stem(m).lower() == stem:
                            idx = i
                            break
                except Exception:
                    idx = 0
                lines.append(f"· 模型：{('第 ' + str(idx) + ' 个 · ') if idx else ''}{mname}")

                for k in ("尺寸", "步数", "CFG", "Guidance", "档位", "LoRA", "采样器", "种子"):
                    v = info.get(k)
                    if v not in (None, "", "—"):
                        lines.append(f"· {k}：{v}")
                yield event.plain_result("\n".join(lines))
        except Exception as e:
            logger.error(f"/sd random 失败: {e}")
            yield event.plain_result("❌ 随机出图失败，请检查日志")

    @sd.command("gen")  # 生成图像指令
    async def generate_image(self, event: AstrMessageEvent, prompt: str):
        """生成图像指令
        Args:
            prompt: 图像描述提示词
        """
        raw = (prompt or "").strip()
        key = event.unified_msg_origin
        # 非 again 请求：强制清掉上一张的提示词缓存，避免串味
        if raw.lower() not in ("again", "再来一次", "再来"):
            try:
                self._last_final.pop(key, None)
                self._last_gen.pop(key, None)
            except Exception:
                pass

        # /sd gen again：复用该会话上一次的生成请求
        _CMD_WORDS = {"again", "再来一次", "再来", "random", "query", "gen", "help",
                      "model", "select", "queue", "add", "de", "style", "seed",
                      "step", "res", "verbose", "upscale", "LLM", "i2i"}
        if raw.lower() in ("again", "再来一次", "再来"):
            final = getattr(self, "_last_final", {}).get(key)
            _fp = str((final or {}).get("positive") or "").strip()
            if final and _fp.lower() in _CMD_WORDS:
                logger.warning(f"[/sd gen again] 缓存被命令字污染({_fp!r})，已丢弃")
                final = None
            if final and len(_fp) < 15:
                logger.warning(f"[/sd gen again] 缓存提示词过短({_fp!r})，已丢弃")
                final = None
            if final:
                async for result in self._run_generate_image(
                    event,
                    "",
                    allow_generate_prompt=False,
                    allow_extract_prompt=False,
                    forced_positive=final.get("positive"),
                    forced_negative=final.get("negative"),
                ):
                    yield result
                return
            cached = getattr(self, "_last_gen", {}).get(key)
            if not cached:
                yield event.plain_result("⚠️ 这个会话还没有生成记录，先发一次 /sd gen <提示词>")
                return
            raw = cached
            logger.info(f"[/sd gen again] 复用上次请求: {raw[:60]}")
        else:
            if not raw:
                yield event.plain_result("⚠️ 需要提供提示词，或发 /sd gen again 重复上一张")
                return
            self._last_gen[key] = raw

        async for result in self._run_generate_image(
            event,
            raw,
            allow_generate_prompt=True,
            allow_extract_prompt=True
        ):
            yield result

    @sd.command("verbose")  # 切换详细输出模式
    async def set_verbose(self, event: AstrMessageEvent):
        """切换详细输出模式（verbose）"""
        try:
            # 读取当前状态并取反
            current_verbose = self.config.get("verbose", True)
            new_verbose = not current_verbose

            # 更新配置
            self.config["verbose"] = new_verbose
            self.config.save_config()

            # 发送反馈消息
            status = "开启" if new_verbose else "关闭"
            yield event.plain_result(f"📢 详细输出模式已{status}")
        except Exception as e:
            logger.error(f"切换详细输出模式失败: {e}")
            yield event.plain_result("❌ 切换详细模式失败，请检查日志")

    @sd.command("upscale") # 切换图像增强模式
    async def set_upscale(self, event: AstrMessageEvent):
        """设置图像增强模式（enable_upscale）"""
        try:
            # 获取当前的 upscale 配置值
            current_upscale = self.config.get("enable_upscale", False)

            # 切换 enable_upscale 配置
            new_upscale = not current_upscale

            # 更新配置
            self.config["enable_upscale"] = new_upscale
            self.config.save_config()

            # 发送反馈消息
            status = "开启" if new_upscale else "关闭"
            yield event.plain_result(f"📢 图像增强模式已{status}")

        except Exception as e:
            logger.error(f"切换图像增强模式失败: {e}")
            yield event.plain_result("❌ 切换图像增强模式失败，请检查日志")

    # ================= 全局提示词增删（/sd add /sd de）=================
    def _prompt_fragments(self, key: str) -> list:
        try:
            raw = self.config.get(key)
            if isinstance(raw, list):
                items = raw
            else:
                items = str(raw or "").split(",")
            return [x.strip() for x in items if str(x).strip()]
        except Exception:
            return []

    def _save_prompt_fragments(self, key: str, items: list) -> None:
        uniq = []
        for x in items:
            x = str(x).strip()
            if x and x.lower() not in [u.lower() for u in uniq]:
                uniq.append(x)
        self.config[key] = ", ".join(uniq)
        try:
            self.config.save_config()
        except Exception:
            pass

    def _is_cjk_prompt(self, text: str) -> bool:
        """提示词是否以中文为主（这类文本对 Danbooru tag 模型几乎无效）"""
        try:
            cjk = len(re.findall(r"[\u4e00-\u9fff]", text or ""))
            ascii_letters = len(re.findall(r"[a-zA-Z]", text or ""))
            return cjk >= 4 and ascii_letters < cjk * 1.5
        except Exception:
            return False

    def _suffix_cfg(self, key: str, default: str) -> str:
        """风格后缀取值：配置里存在就用配置（允许空串 = 不追加），否则用内置默认"""
        try:
            raw = self.config.get(key, None)
            if raw is None:
                return str(default)
            return str(raw)
        except Exception:
            return str(default)

    def _apply_prompt_fragments(self, text: str) -> str:
        """追加 prompt_add 里的片段，再剔除 prompt_remove 里的片段（自动规范化）"""
        out = _norm_prompt(text)
        for frag in self._prompt_fragments("prompt_add"):
            f = _norm_frag(frag)
            if f and f.lower() not in out.lower():
                out = _norm_prompt(out + ", " + f)
        for frag in self._prompt_fragments("prompt_remove"):
            f = _norm_frag(frag)
            if not f:
                continue
            try:
                out = re.sub(re.escape(f), "", out, flags=re.IGNORECASE)
            except Exception:
                pass
        return _norm_prompt(out)

    def _apply_negative_fragments(self, text: str) -> str:
        """负向追加 prompt_add_neg、剔除 prompt_remove_neg（自动规范化）"""
        out = _norm_prompt(text)
        for frag in self._prompt_fragments("prompt_add_neg"):
            f = _norm_frag(frag)
            if f and f.lower() not in out.lower():
                out = _norm_prompt(out + ", " + f)
        for frag in self._prompt_fragments("prompt_remove_neg"):
            f = _norm_frag(frag)
            if not f:
                continue
            try:
                out = re.sub(re.escape(f), "", out, flags=re.IGNORECASE)
            except Exception:
                pass
        return _norm_prompt(out)

    def _raw_arg(self, event, cmd: str, fallback: str = "") -> str:
        """从完整消息文本里取参数（保留空格；某些平台会把 arg 截断到第一个词）"""
        pat = re.compile(r"/sd\s+" + re.escape(cmd) + r"\b\s*(.*)$", re.I | re.S)

        candidates = []
        try:
            candidates.append(str(getattr(event, "message_str", "") or ""))
        except Exception:
            pass
        # TF / QQ 的组件里可能保留完整文本，逐个拼起来对比
        try:
            chain = getattr(getattr(event, "message_obj", None), "message", None) or []
            parts = []
            for comp in chain:
                t = getattr(comp, "text", None)
                if isinstance(t, str):
                    parts.append(t)
            if parts:
                candidates.append("".join(parts))
                candidates.append(" ".join(parts))
        except Exception:
            pass

        best = ""
        for c in candidates:
            m = pat.search(c or "")
            if m:
                val = m.group(1).strip()
                if len(val) > len(best):
                    best = val
        if best:
            logger.info(f"[片段] 解析到参数: {best!r}")
            return best
        logger.info(f"[片段] 未能解析参数（cmd={cmd}, candidates={[len(c) for c in candidates]}）")
        return (fallback or "").strip()

    @sd.command("add")  # 追加全局提示词片段
    async def add_prompt_fragment(self, event: AstrMessageEvent, arg: str = ""):
        """用法：/sd add [-]<片段>[, <片段2> ...] ｜ /sd add（查看）｜ /sd add 清空"""
        try:
            a = self._raw_arg(event, "add", arg)
            if not a:
                adds = self._prompt_fragments("prompt_add")
                removes = self._prompt_fragments("prompt_remove")
                adds_neg = self._prompt_fragments("prompt_add_neg")
                removes_neg = self._prompt_fragments("prompt_remove_neg")
                yield event.plain_result(
                    "📝 正向追加：" + ("、".join(adds) if adds else "（空）") +
                    "\n🚫 正向屏蔽：" + ("、".join(removes) if removes else "（空）") +
                    "\n📝 反向追加：" + ("、".join(adds_neg) if adds_neg else "（空）") +
                    "\n🚫 反向屏蔽：" + ("、".join(removes_neg) if removes_neg else "（空）") +
                    "\n\n用法（逗号分隔可一次加多个）：\n"
                    "  /sd add <片段>              → 正向追加\n"
                    "  /sd add -<片段>             → 反向追加\n"
                    "  /sd add full body, snow     → 一次加两个\n"
                    "  /sd de <片段> / -<片段>      → 删除或屏蔽\n"
                    "  /sd add 清空                → 全部清空"
                )
                return
            if a in ("清空", "clear", "reset"):
                for _k in ("prompt_add", "prompt_remove", "prompt_add_neg", "prompt_remove_neg"):
                    self._save_prompt_fragments(_k, [])
                yield event.plain_result("🧹 已清空所有追加与屏蔽片段（正/反）")
                return

            a = a.replace("\u3000", " ").strip()
            neg_flag = False
            if a[:1] in ("-", "－", "—", "−"):
                neg_flag = True
                a = a[1:].lstrip()
            elif a[:1] == "+":
                a = a[1:].lstrip()
            items = [x for x in (_norm_frag(p) for p in re.split(r"[,，、;；|]", a)) if x]
            if not items:
                yield event.plain_result("⚠️ 片段不能为空：/sd add [-]<片段>（减号后可以带空格）")
                return

            key = "prompt_add_neg" if neg_flag else "prompt_add"
            _side = "反向" if neg_flag else "正向"
            adds = self._prompt_fragments(key)
            low_set = {x.lower() for x in adds}
            added, dup = [], []
            for it in items:
                if it.lower() in low_set:
                    dup.append(it)
                else:
                    adds.append(it)
                    low_set.add(it.lower())
                    added.append(it)
            if added:
                self._save_prompt_fragments(key, adds)
            msg = []
            if added:
                msg.append(f"✅ 已追加（{_side}）：{'、'.join(added)}")
            if dup:
                msg.append(f"ℹ️ 已存在，跳过：{'、'.join(dup)}")
            msg.append(f"当前{_side}追加：{'、'.join(self._prompt_fragments(key)) or '（空）'}")
            yield event.plain_result("\n".join(msg))
        except Exception as e:
            logger.error(f"add 片段失败: {e}")
            yield event.plain_result("❌ 追加失败，请检查日志")

    @sd.command("de")  # 移除/屏蔽全局提示词片段
    async def del_prompt_fragment(self, event: AstrMessageEvent, arg: str = ""):
        """用法：/sd de [-]<片段>[, <片段2> ...]
        优先级：从「追加」里删 → 从「屏蔽」里撤销 → 都不在才加入「屏蔽」"""
        try:
            a = self._raw_arg(event, "de", arg)
            if not a:
                yield event.plain_result("用法：/sd de [-]<片段>[, <片段2> ...]")
                return

            a = a.replace("\u3000", " ").strip()
            neg_flag = False
            if a[:1] in ("-", "－", "—", "−"):
                neg_flag = True
                a = a[1:].lstrip()
            elif a[:1] == "+":
                a = a[1:].lstrip()
            items = [x for x in (_norm_frag(p) for p in re.split(r"[,，、;；|]", a)) if x]
            if not items:
                yield event.plain_result("⚠️ 片段不能为空：/sd de [-]<片段>（减号后可以带空格）")
                return

            key_add = "prompt_add_neg" if neg_flag else "prompt_add"
            key_rm = "prompt_remove_neg" if neg_flag else "prompt_remove"
            _side = "反向" if neg_flag else "正向"

            adds = list(self._prompt_fragments(key_add))
            rms = list(self._prompt_fragments(key_rm))

            def _low(x: str) -> str:
                return _norm_frag(x).lower()

            removed_add, undo_rm, new_rm = [], [], []
            for f in items:
                low = _low(f)
                hit = [x for x in adds if _low(x) == low or low in _low(x) or _low(x) in low]
                if hit:
                    adds = [x for x in adds if x not in hit]
                    removed_add += hit
                    continue
                hit2 = [x for x in rms if _low(x) == low or low in _low(x) or _low(x) in low]
                if hit2:
                    rms = [x for x in rms if x not in hit2]
                    undo_rm += hit2
                    continue
                rms.append(f)
                new_rm.append(f)

            self._save_prompt_fragments(key_add, adds)
            self._save_prompt_fragments(key_rm, rms)

            msg = []
            if removed_add:
                msg.append(f"✅ 已从{_side}追加移除：{'、'.join(removed_add)}")
            if undo_rm:
                msg.append(f"↩️ 已撤销{_side}屏蔽：{'、'.join(undo_rm)}")
            if new_rm:
                msg.append(f"🚫 已加入{_side}屏蔽（会从最终提示词剔除）：{'、'.join(new_rm)}")
            if not msg:
                msg.append("ℹ️ 没有任何变化")
            msg.append(f"当前{_side}追加：{'、'.join(self._prompt_fragments(key_add)) or '（空）'}")
            msg.append(f"当前{_side}屏蔽：{'、'.join(self._prompt_fragments(key_rm)) or '（空）'}")
            yield event.plain_result("\n".join(msg))
        except Exception as e:
            logger.error(f"de 片段失败: {e}")
            yield event.plain_result("❌ 移除失败，请检查日志")

    @sd.command("LLM")  # 开启/关闭/切换 LLM 提示词扩写
    async def set_generate_prompt(self, event: AstrMessageEvent, arg: str = ""):
        """用法：/sd LLM on | /sd LLM off | /sd LLM（不带参数=切换）"""
        try:
            current_setting = bool(self.config.get("enable_generate_prompt", False))
            a = (arg or "").strip().lower()
            if a in ("on", "true", "1", "开", "开启", "打开"):
                new_setting = True
            elif a in ("off", "false", "0", "关", "关闭", "关掉"):
                new_setting = False
            else:
                new_setting = not current_setting
            self.config["enable_generate_prompt"] = new_setting
            self.config.save_config()

            status = "开启" if new_setting else "关闭"
            tip = ("（提示词原样送进模型，不再经 LLM 改写）" if not new_setting
                   else "（提示词会先交给默认对话模型扩写）")
            yield event.plain_result(f"📢 提示词生成功能已{status}{tip}")
        except Exception as e:
            logger.error(f"切换生成提示词功能失败: {e}")
            yield event.plain_result("❌ 切换生成提示词功能失败，请检查日志")

    @sd.command("headtail") # 切换全局正面提示词添加位置
    async def switch_positive_prompt_add_in_head_or_tail(self, event: AstrMessageEvent):
        """切换全局正面提示词添加位置"""
        try:
            current_setting = self.config.get("global_prompt_group").get("positive_prompt_add_in_head_or_tail_switch", False)
            new_setting = not current_setting
            self.config["global_prompt_group"]["positive_prompt_add_in_head_or_tail_switch"] = new_setting
            self.config.save_config()

            status = "头部" if new_setting else "尾部"
            yield event.plain_result(f"📢 全局正面提示词现将添加在 {status}")
        except Exception as e:
            logger.error(f"切换全局正面提示词位置失败: {e}")
            yield event.plain_result("❌ 切换全局正面提示词位置失败，请检查日志")

    @sd.command("prompt") # 切换显示正面提示词功能
    async def set_show_prompt(self, event: AstrMessageEvent):
        """切换显示正面提示词功能"""
        try:
            current_setting = self.config.get("enable_show_positive_prompt", False)
            new_setting = not current_setting
            self.config["enable_show_positive_prompt"] = new_setting
            self.config.save_config()

            status = "开启" if new_setting else "关闭"
            yield event.plain_result(f"📢 显示正面提示词功能已{status}")
        except Exception as e:
            logger.error(f"切换显示正面提示词功能失败: {e}")
            yield event.plain_result("❌ 切换显示正面提示词功能失败，请检查日志")

    @sd.command("pprompt")  # 设置生效的用户预设正面提示词
    async def set_user_positive_prompt(self, event: AstrMessageEvent, pprompt: int):
        """设置生效的用户预设正面提示词"""
        try:
            if pprompt not in [0, 1, 2, 3]:
                yield event.plain_result("⚠️ 可选择的用户正面提示词序号仅有 0、1、2、3")
                return

            self.config["user_prompt_group"]["user_positive_prompt_group"]["user_positive_prompt_list"] = pprompt
            self.config.save_config()

            yield event.plain_result(f"➕{pprompt} 现在使用：用户预设正面提示词{pprompt}")
        except Exception as e:
            logger.error(f"设置用户正面提示词失败: {e}")
            yield event.plain_result("❌ 设置用户预设正面提示词失败，请检查日志")

    @sd.command("nprompt")  # 设置生效的用户预设负面提示词
    async def set_user_negative_prompt(self, event: AstrMessageEvent, nprompt: int):
        """设置生效的用户预设负面提示词"""
        try:
            if nprompt not in [0, 1, 2, 3]:
                yield event.plain_result("⚠️ 可选择的用户负面提示词序号仅有 0、1、2、3")
                return

            self.config["user_prompt_group"]["user_negative_prompt_group"]["user_negative_prompt_list"] = nprompt
            self.config.save_config()

            yield event.plain_result(f"➖{nprompt} 现在使用：用户预设负面提示词{nprompt}")
        except Exception as e:
            logger.error(f"设置用户负面提示词失败: {e}")
            yield event.plain_result("❌ 设置用户预设负面提示词失败，请检查日志")


    @sd.command("timeout")  # 设置会话超时时间
    async def set_timeout(self, event: AstrMessageEvent, time: int):
        """设置会话超时时间"""
        try:
            if time < 10 or time > 1800:
                yield event.plain_result("⚠️ 超时时间需设置在 10秒 到 1800秒 范围内")
                return

            self.config["session_timeout_time"] = time
            self.config.save_config()

            yield event.plain_result(f"⏲️ 会话超时时间已设置为 {time} 秒")
        except Exception as e:
            logger.error(f"设置会话超时时间失败: {e}")
            yield event.plain_result("❌ 设置会话超时时间失败，请检查日志")

    @sd.command("conf") # 输出当前各项配置
    async def show_conf(self, event: AstrMessageEvent):
        """打印当前图像生成参数，包括当前使用的模型"""
        try:
            global_positive_prompt_switch = self.config.get("global_prompt_group").get("global_positive_prompt_switch", False)  # 获取全局正面提示词开关状态
            global_negative_prompt_switch = self.config.get("global_prompt_group").get("global_negative_prompt_switch", False)  # 获取全局负面提示词开关状态

            pprompt = self.config["user_prompt_group"]["user_positive_prompt_group"]["user_positive_prompt_list"]  # 获取生效的用户预设正面提示词序号
            nprompt = self.config["user_prompt_group"]["user_negative_prompt_group"]["user_negative_prompt_list"]  # 获取生效的用户预设负面提示词序号

            user_positive_prompt0 = self.config["user_prompt_group"]["user_positive_prompt_group"]["user_positive_prompt0"] # 获取正面提示词组0
            user_positive_prompt1 = self.config["user_prompt_group"]["user_positive_prompt_group"]["user_positive_prompt1"] # 获取正面提示词组1
            user_positive_prompt2 = self.config["user_prompt_group"]["user_positive_prompt_group"]["user_positive_prompt2"] # 获取正面提示词组2
            user_positive_prompt3 = self.config["user_prompt_group"]["user_positive_prompt_group"]["user_positive_prompt3"] # 获取正面提示词组3
            user_negative_prompt0 = self.config["user_prompt_group"]["user_negative_prompt_group"]["user_negative_prompt0"] # 获取负面提示词组0
            user_negative_prompt1 = self.config["user_prompt_group"]["user_negative_prompt_group"]["user_negative_prompt1"] # 获取负面提示词组1
            user_negative_prompt2 = self.config["user_prompt_group"]["user_negative_prompt_group"]["user_negative_prompt2"] # 获取负面提示词组2
            user_negative_prompt3 = self.config["user_prompt_group"]["user_negative_prompt_group"]["user_negative_prompt3"] # 获取负面提示词组3

            gen_params = self._get_generation_params()  # 获取当前图像参数
            scale_params = self._get_upscale_params()   # 获取图像增强参数
            prompt_guidelines = self.config.get("prompt_guidelines").strip() or "未设置"  # 获取提示词限制

            positive_prompt_add_in_head_or_tail_switch = self.config.get("global_prompt_group").get('positive_prompt_add_in_head_or_tail_switch',False) # 获取全局正面提示词添加位置

            verbose = self.config.get("verbose", True)  # 获取详略模式
            upscale = self.config.get("enable_upscale", False)  # 图像增强模式
            show_positive_prompt = self.config.get("enable_show_positive_prompt", False)  # 是否显示正面提示词
            generate_prompt = self.config.get("enable_generate_prompt", False)  # 是否启用生成提示词

            conf_message = (
                f"⚙️  图像生成参数:\n{gen_params}\n\n"
                f"⬅️➡️  全局正面提示词加在 {'头部' if positive_prompt_add_in_head_or_tail_switch else '尾部'}\n\n"
                f"➕  生效的用户预设正面提示词序号:{pprompt}\n"
                f"➖  生效的用户预设负面提示词序号:{nprompt}\n\n"
                f"➕0  用户预设正面提示词组0:{user_positive_prompt0}\n"
                f"➕1  用户预设正面提示词组1:{user_positive_prompt1}\n"
                f"➕2  用户预设正面提示词组2:{user_positive_prompt2}\n"
                f"➕3  用户预设正面提示词组3:{user_positive_prompt3}\n"
                f"➖0  用户预设负面提示词组0:{user_negative_prompt0}\n"
                f"➖1  用户预设负面提示词组1:{user_negative_prompt1}\n"
                f"➖2  用户预设负面提示词组2:{user_negative_prompt2}\n"
                f"➖3  用户预设负面提示词组3:{user_negative_prompt3}\n\n"
                f"🔍  图像增强参数:\n{scale_params}\n\n"
                f"🛠️  提示词附加要求: {prompt_guidelines}\n\n"
                f"📢  详细输出模式: {'开启' if verbose else '关闭'}\n\n"
                f"🔧  图像增强模式: {'开启' if upscale else '关闭'}\n\n"
                f"📝  正面提示词显示: {'开启' if show_positive_prompt else '关闭'}\n\n"
                f"🤖  提示词生成模式: {'开启' if generate_prompt else '关闭'}"
            )

            yield event.plain_result(conf_message)
        except Exception as e:
            logger.error(f"获取生成参数失败: {e}")
            yield event.plain_result("❌ 获取图像生成参数失败，请检查配置是否正确")

    @sd.command("help") # 帮助指令
    async def show_help(self, event: AstrMessageEvent):
        """显示SDGenerator插件所有可用指令及其描述"""
        help_msg = [
            "🖼️ **Stable Diffusion 插件帮助指南**",
            "该插件用于调用 Stable Diffusion WebUI 的 API 生成图像并管理相关模型资源。",
            "",
            "📜 **主要功能指令**:",
            "- `/sd gen [提示词]`：生成图片，例如 `/sd gen 星空下的城堡`。",
            "- `/sd gen again`：把**上一次的提示词与参数**再生成一次（每个会话独立记忆）。",
            "- `/sd i2i [强度] [提示词]`：**图生图** —— 消息带图、或引用一张图后发命令。",
            "  · 沿用当前类别的底模与风格 LoRA（先 `/sd select case N` 切对类别再 i2i）",
            "  · 例：`/sd i2i 0.35 黄昏逆光，胶片颗粒`",
            "  · **强度说明**（默认 0.55）：",
            "      0.15–0.30　几乎不动，只微调细节/光线（保构图）",
            "      0.35–0.50　换风格/换光照，结构基本保留（最常用）",
            "      0.55–0.70　明显改动，构图会变（默认值）",
            "      0.75–0.95　几乎完全重画，只留一点点轮廓",
            "- `/sd check`：检查 WebUI 的连接状态。",
            "- `/sd conf`：显示当前使用配置，包括模型、参数和提示词设置。",
            "- `/sd help`：显示本帮助信息。",
            "",
            "➕➖ **正负提示词设置指令**:",
            "- `/sd headtail`：切换全局正面提示词添加位置（头部或尾部）。",
            "- `/sd add <片段>`：全局**正向**追加（每次出图都会加上）。",
            "- `/sd add -<片段>`：全局**反向**追加（减号开头；CFG>1 时生效）。",
            "- `/sd de <片段>` / `/sd de -<片段>`：从正向/反向追加里移除（或加入屏蔽）。",
            "- `/sd add 清空`：清空正向+反向的追加与屏蔽。",
            "- `/sd pprompt`： 设置生效的用户预设正面提示词（0，1，2，3）。",
            "- `/sd nprompt`： 设置生效的用户预设负面提示词（0，1，2，3）。",
            "",
            "🔧 **高级功能指令**:",
            "- `/sd verbose`：切换详细输出模式，用于实时告知目前AI生图进行到了哪个阶段。",
            "- `/sd upscale`：切换图像增强模式（用于超分辨率放大或高分修复）。",
            "- `/sd LLM on|off`：开启/关闭 LLM 改写提示词（off 时你的提示词原样送进模型）",
            "- `/sd prompt`：开启时，用户发起AI生图请求后，将发送一条消息，内容为送入到Stable diffusion的正面提示词",
            "- `/sd timeout [秒数]`：设置连接超时时间（建议范围：10 到 1800 秒）。",
            "- `/sd res [宽度] [高度]`：设置分辨率（**全局通用**，1-2048）",
            "- `/sd step [步数]`：设置步数（**全局通用**，发 0 恢复自动）\n  · SD/COMFY 12–48　· ANIMA 4–12　· 3D 4–40　· FLUX 12–32",
            "- `/sd batch [数量]`：设置发出AI生图请求后，每轮生成的图片数量（范围： 1 到 10 张）。"
            "- `/sd iter [次数]`：设置迭代次数（范围： 1 到 5 次）。"
            "",
            "🎨 **各类别默认风格**：",
            "- 1 SD / 2 COMFY：纯提示词，不加料",
            "- **3 ANIMA：暖光柔焦**（@4x0style + 暖色逆光 + 轻雾 + 柔焦 + 鬼针草V3.9 + 细节LoRA，CFG 1.5）",
            "- 4 KREA：电影级光效（两段式精修 + 上帝光/电影构图/暖光/胶片辉光 + OpticalRealism 后期）",
            "- 5 FLUX3D / 6 FLUX / 7 DUSK：各自内置风格词",
            "",
            "🖼️ **基本模型与微调模型指令**:",
            "- `/sd model`：列出 7 类 AI（1 SD / 2 COMFY / 3 ANIMA最强 / 4 KREA白垩光 / 5 FLUX3D / 6 FLUX / 7 DUSK）。",
            "- `/sd select case <1-7>`：选择类别（1=SD 2=COMFY 3=ANIMA 4=KREA白垩光 5=FLUX3D 6=FLUX 7=DUSK）。",
            "- `/sd select model`：列出当前类别的模型，带「质量排名」列。",
            "- `/sd select model <编号>`：按编号切换模型（3D 类别可多选：`/sd select model 1,2`）。",
            "- `/sd lora`：列出所有可用的 LoRA 模型。",
            "- `/sd embedding`：显示所有已加载的 Embedding 模型。",
            "",
            "🎨 **采样器与上采样算法指令**:",
            "- `/sd sampler list`：列出支持的采样器。",
            "- `/sd sampler set [索引]`：根据索引配置采样器，用于调整生成效果。",
            "- `/sd upscaler list`：列出支持的上采样算法。",
            "- `/sd upscaler set [索引]`：根据索引设置上采样算法。",
            "",
            "ℹ️ **注意事项**:",
            "- 如启用自动生成提示词功能，则会使用 LLM 利用提供的内容来生成提示词。",
            "- 如未启用自动生成提示词功能，若提供的自定义提示词中包含空格，则应使用 “~”（英文波浪号） 替代所有提示词中的空格，否则输入的自定义提示词组将在空格处中断。你可以在配置中修改想使用的字符。",
            "- 模型、采样器和其他资源的索引需要使用对应 `list` 命令获取后设置！",
            "- 「质量排名」是该模型在**同一类别内**的综合观感排序，第 1 名最强；未评级表示新加入或未评估。",
        ]
        yield event.plain_result("\n".join(help_msg))

    @command("index")
    async def sd_help_table(self, event: AstrMessageEvent):
        """显示 SDGen 所有命令（表格）"""
        table = [
            "🖼️ SDGen 命令表",
            "",
            "| 命令 | 说明 |",
            "| --- | --- |",
            "| /sd gen <提示词> | 生成图片 |",
            "| /sd gen 正向提示词：…，反向提示词：… | 带标签写法(中英文/全半角冒号均可) |",
            "| /sd gen again | 复用上一次提示词与参数再来一张 |",
            "| /sd check | 检查 WebUI 连接 |",
            "| /sd conf | 显示当前配置 |",
            "| /sd res <宽> <高> | 设置分辨率(1-2048) |",
            "| /sd step <步数> | 设置步数(可选 12-48) |",
            "| /sd make level <1-N> | 画质强度(SD:1-3，COMFY:1-5) |",
            "| /sd query | 查询出图进度(卡住自动中断) |",
            "| /sd batch <数量> | 每轮张数(1-10) |",
            "| /sd iter <次数> | 迭代次数(1-5) |",
            "| /sd timeout <秒> | 连接超时(10-1800) |",
            "| /sd verbose | 切换详细输出 |",
            "| /sd upscale | 切换图像增强 |",
            "| /sd LLM | 切换 LLM 生成提示词 |",
            "| /sd prompt | 切换显示正面提示词 |",
            "| /sd headtail | 全局提示词加头/尾 |",
            "| /sd pprompt <0-3> | 用户正面预设 |",
            "| /sd nprompt <0-3> | 用户负面预设 |",
            "| /sd model | 第一步：列出 2 类 AI（SD / COMFY） |",
            "| /sd select case <1-7> | 第二步：选择类别（4=KREA 5=FLUX3D 7=DUSK） |",
            "| /sd select model | 第三步：列出该类别模型（带质量排名） |",
            "| /sd select model <编号> | 选择该类别下的模型 |",
            "| /sd lora | 列出 LoRA |",
            "| /sd embedding | 列出 Embedding |",
            "| /sd sampler list | 列出采样器 |",
            "| /sd sampler set <索引> | 设置采样器 |",
            "| /sd upscaler list | 列出上采样算法 |",
            "| /sd upscaler set <索引> | 设置上采样算法 |",
            "| /sd help | 原版详细帮助 |",
            "",
            "📊 质量排名：同一类别内的综合观感排序（第1名最强），未评级=新模型/未评估。",
            "🧩 类别说明：",
            "· 1 = SD（A1111/Forge）—— 二次元画风最强，模型最多",
            "· 2 = COMFY（ComfyUI）—— Flux.2 / Qwen-Image / SD3.5 等新架构",
        ]
        yield event.plain_result("\n".join(table))

    @sd.command("res") # 设置生成图像的宽和高
    async def set_resolution(self, event: AstrMessageEvent, width: int,height: int ):
        """设置分辨率"""
        try:
            if not isinstance(height, int) or not isinstance(width, int) or height < 1 or width < 1 or height > 2048 or width > 2048:
                yield event.plain_result("⚠️ 分辨率仅支持:1-2048之间的任意整数")
                return

            self.config["default_params"]["height"] = height
            self.config["default_params"]["width"] = width
            # 按类别独立保存（ComfyUI 类别读自己的键）
            _case = int(getattr(self, "current_case", 1) or 1)
            self.config["global_res"] = f"{width}x{height}"   # 全局分辨率
            try:
                self.config["krea_base_w"] = width
                self.config["krea_base_h"] = height
            except Exception:
                pass
            _rkey = {1: "res_sd", 2: "res_comfy", 3: "res_anima",
                     4: "res_style", 5: "res_flux3d", 6: "res_flux",
                     7: "res_dusk"}.get(_case, "res_sd")
            self.config[_rkey] = f"{width}x{height}"
            self.config.save_config()

            _cname = self._case_name(_case)
            if _case in (3, 4):
                yield event.plain_result(
                    f"✅ {_cname} 分辨率已设为: {width}×{height}（仅对该类别生效）"
                )
            else:
                yield event.plain_result(f"✅ 图像生成的分辨率已设置为: 宽度——{width}，高度——{height}")
        except Exception as e:
            logger.error(f"设置分辨率失败: {e}")
            yield event.plain_result("❌ 设置分辨率失败，请检查日志")

    @sd.command("step")# 设置生成图像的步数
    async def set_step(self, event: AstrMessageEvent, step: int):
        """设置步数：允许区间为 min+5% ~ max-5%"""
        try:
            case = int(getattr(self, "current_case", 1) or 1)
            # 按类别给区间：SD/COMFY 走 A1111 与 SDXL，步数需求高；
            # ANIMA 是 turbo（4~12 步甜点）；3D 类别含 Krea turbo 与 FLUX dev；FLUX 是 dev 模型
            RANGES = {
                1: (12, 48),   # SD（A1111）
                2: (12, 48),   # COMFY（SDXL）
                3: (4, 12),    # ANIMA（turbo，8 步最佳）
                4: (12, 48),   # STYLE（SDXL LoRA）
                7: (12, 48),   # DUSK（SDXL）
                5: (4, 40),    # 3D：Krea turbo 4~12 / FLUX dev 16~32
                6: (12, 32),   # FLUX（dev 模型，步数太少会糊）
            }
            lo, hi = RANGES.get(case, (4, 48))
            cname = self._case_name(case)

            if step == 0:                               # 恢复按档位自动
                self.config["global_steps"] = 0
                try:
                    self.config.save_config()
                except Exception:
                    pass
                yield event.plain_result(
                    f"✅ 已恢复自动步数（{cname} 按画质档位计算）"
                )
                return
            if step < lo or step > hi:
                yield event.plain_result(
                    f"⚠️ {cname} 类别的步数范围是 {lo}–{hi}"
                    + ("（turbo 模型 4~12 步即可）" if case == 3 else "")
                    + "\n发 /sd step 0 可恢复自动"
                )
                return

            self.config["default_params"]["steps"] = step
            self.config["global_steps"] = step          # 全局覆盖：所有类别生效
            self.config.save_config()

            yield event.plain_result(
                f"✅ 步数已设置为: {step}\n（已对所有类别生效，含 ANIMA/FLUX/3D；发 /sd step 0 可恢复自动）"
            )
        except Exception as e:
            logger.error(f"设置步数失败: {e}")
            yield event.plain_result("❌ 设置步数失败，请检查日志")

    @sd.command("batch") # 设置一次性生成的图片数量
    async def set_batch_size(self, event: AstrMessageEvent, batch_size: int):
        """设置批量生成的图片数量"""
        try:
            if batch_size < 1 or batch_size > 10:
                yield event.plain_result("⚠️ 图片生成的批数量需设置在 1 到 10 之间")
                return

            self.config["default_params"]["batch_size"] = batch_size
            self.config.save_config()

            yield event.plain_result(f"✅ 图片生成批数量已设置为: {batch_size}")
        except Exception as e:
            logger.error(f"设置批量生成数量失败: {e}")
            yield event.plain_result("❌ 设置图片生成批数量失败，请检查日志")

    @sd.command("iter") # 设置生成图像的迭代次数
    async def set_n_iter(self, event: AstrMessageEvent, n_iter: int):
        """设置生成迭代次数"""
        try:
            if n_iter < 1 or n_iter > 5:
                yield event.plain_result("⚠️ 图片生成的迭代次数需设置在 1 到 5 之间")
                return

            self.config["default_params"]["n_iter"] = n_iter
            self.config.save_config()

            yield event.plain_result(f"✅ 图片生成的迭代次数已设置为: {n_iter}")
        except Exception as e:
            logger.error(f"设置生成迭代次数失败: {e}")
            yield event.plain_result("❌ 设置图片生成的迭代次数失败，请检查日志")

    @sd.group("make")
    def make(self):
        pass

    @make.command("level")
    async def set_quality_level(self, event: AstrMessageEvent, level: int):
        """设置画质强度：SD 为 1-3，COMFY 为 1-5"""
        logger.info(f"[/sd make level] 命令已触发 level={level} case={self.current_case}")
        try:
            case = int(getattr(self, "current_case", 1) or 1)
            max_level = 5 if case == 2 else 3
            if level < 1 or level > max_level:
                if case == 2:
                    yield event.plain_result(
                        "⚠️ COMFY 强度范围是 1-5：1=无重绘 2=1.5x 3=2.0x 4=2.0x+高步 5=2.5x(最慢)"
                    )
                elif case in (3, 4):
                    yield event.plain_result(
                        f"⚠️ {self._case_name(case)} 强度范围是 1-3："
                        "1=快速(6步/小图) 2=标准(8步) 3=精细(12步/大图)"
                    )
                else:
                    yield event.plain_result(
                        "⚠️ SD 强度范围是 1-3：1=低(快) 2=中 3=高(极限)"
                    )
                return
            # 全局档位：所有类别共用一个值（各类别按自己的上限裁剪）
            self.config["global_quality_level"] = level
            # 后置放大会让画面变虚，统一改为 Hires 重绘，不再做后置放大
            self.config["enable_upscale"] = False
            self.config.save_config()

            if case == 2:
                names = {
                    1: "COMFY-1 无重绘（最快）",
                    2: "COMFY-2 Hires 1.5x",
                    3: "COMFY-3 Hires 2.0x",
                    4: "COMFY-4 Hires 2.0x + 高步重绘（慢）",
                    5: "COMFY-5 Hires 2.5x（最慢，细节最多）",
                }
            elif case in (3, 4):
                cn = self._case_name(case)
                if case == 3:
                    names = {
                        1: f"{cn}-1 快速（6 步，624×912，约 15 秒）",
                        2: f"{cn}-2 标准（8 步，832×1216，约 20 秒）",
                        3: f"{cn}-3 精细（12 步，1024×1520，约 40 秒）",
                    }
                else:
                    names = {
                        1: f"{cn}-1 快速（6 步，768×768）",
                        2: f"{cn}-2 标准（8 步，1024×1024）",
                        3: f"{cn}-3 精细（12 步，1280×1280）",
                    }
            else:
                names = {
                    1: "低（快：无 Hires，512x1024，约 4 秒）",
                    2: "中（Hires 1.5x，768x1536，约 10 秒）",
                    3: "高（Hires 2.0x 重绘，1024x2048，约 45 秒）",
                }
            yield event.plain_result(f"✅ 画质强度已设为 {level}：{names[level]}")
        except Exception as e:
            logger.error(f"设置画质强度失败: {e}")
            yield event.plain_result("❌ 设置画质强度失败，请检查日志")

    @sd.command("model")  # 第一步：只展示 AI 类别（两项）
    async def list_model(self, event: AstrMessageEvent):
        """展示可选的 AI 类别，再进入具体模型选择"""
        try:
            lines = ["🧩 请先选择 AI 类别（共 7 类）", "", "  1-4 类＝二次元向　|　5-6 类＝写实向　|　7＝备用插件", ""]
            emoji = {1: "1️⃣", 2: "2️⃣", 3: "3️⃣", 4: "4️⃣", 5: "5️⃣", 6: "6️⃣", 7: "7️⃣"}
            for c in (1, 2, 3, 4, 5, 6, 7):
                try:
                    models = await self._list_models_by_case(c)
                except Exception:
                    models = []
                if c == 1:
                    lines.append("━━━ 二次元向（1-4 类）━━━")
                elif c == 5:
                    lines.append("")
                    lines.append("━━━ 写实向（5-6 类）━━━")
                lines.append(f"{emoji[c]} {CASE_NAMES[c]} —— {CASE_INTRO[c]}")
                lines.append(f"   现有模型：{len(models)} 个")
                lines.append("")
            lines += [
                f"当前类别：{self._case_name()}",
                "",
                "下一步：",
                "· /sd select case 1|2|3|4|5|6|7",
            ]
            yield event.plain_result("\n".join(lines))
        except Exception as e:
            logger.error(f"展示类别失败: {e}")
            yield event.plain_result("❌ 获取类别信息失败，请检查 WebUI 是否运行")

    @sd.command("select")  # 第二步：选类别；第三步：列模型 / 选模型
    async def select_model(self, event: AstrMessageEvent):
        """支持三种写法：
        /sd select case <1-7>  → 选择 AI 类别（4=KREA 5=FLUX3D 7=DUSK）
        /sd select model       → 列出当前类别的模型（带质量排名）
        /sd select model <n>   → 选择当前类别下第 n 个模型
        """
        raw = (getattr(event, "message_str", "") or "").strip()
        m = re.search(r"select\s+(.*)$", raw, re.IGNORECASE | re.DOTALL)
        rest = (m.group(1).strip() if m else "").strip()
        low = rest.lower()
        logger.info(f"[/sd select] 命令已触发 rest={rest!r}")

        try:
            # ---- 第二步：选择类别 ----
            if low.startswith("case"):
                nums = re.findall(r"\d+", rest)
                if not nums:
                    yield event.plain_result("⚠️ 请指定类别：/sd select case 1-7（1=SD 2=COMFY 3=ANIMA 4=KREA 5=FLUX3D 6=FLUX 7=DUSK）")
                    return
                _shown = int(nums[0])
                case = CASE_DISPLAY_MAP.get(_shown)
                if case is None:
                    yield event.plain_result(
                        "⚠️ 类别只能是 1(SD) / 2(COMFY) / 3(ANIMA) / 4(KREA白垩光) / 5(FLUX3D) / 6(FLUX) / 7(DUSK)")
                    return
                self.current_case = case
                self.config["current_case"] = case
                try:
                    self.config.save_config()
                except Exception:
                    pass
                # 不再单独发确认消息，确认行并入模型列表首行
                async for _r in self._yield_model_list(
                    event,
                    confirm=f"✅ 已切换到 {self._case_name(case)} 类别（{CASE_INTRO[case]}）",
                ):
                    yield _r
                return

            # ---- 第三步之一：列出模型 ----
            if low.startswith("model") and not re.search(r"\d", rest):
                async for _r in self._yield_model_list(event):
                    yield _r
                return

            # ---- 第三步之二：选择模型 ----
            nums = re.findall(r"\d+", rest)
            if nums and int(getattr(self, "current_case", 1) or 1) == 8:
                yield event.plain_result(
                    "ℹ️ 第 7 类（DUSK 黄昏逆光）是固定风格类别，没有可选的模型。\n"
                    "直接 /sd gen <提示词> 出图即可（底模与风格词已固化）。"
                )
                return
            if nums:
                # case 4 支持一次选多个 LoRA：/sd select model 1,3,5
                models = self._ranked_models(await self._list_models_by_case())
                if not models:
                    yield event.plain_result(f"⚠️ {self._case_name()} 类别下暂无模型")
                    return
                picked = []
                for nstr in nums:
                    ix = int(nstr)
                    if ix < 1 or ix > len(models):
                        yield event.plain_result(
                            f"⚠️ 编号范围是 1-{len(models)}，先发 /sd select model 查看列表"
                        )
                        return
                    picked.append(models[ix - 1])

                if self.current_case == 6:
                    names = []
                    for m in picked:
                        if m not in names:
                            names.append(m)
                    try:
                        self.config["flux3d_loras"] = ", ".join(names)
                        self.config.save_config()
                    except Exception:
                        pass
                    yield event.plain_result(
                        "✅ 已选择 " + str(len(names)) + " 个 LoRA（按顺序串联）：\n  "
                        + "\n  ".join(names)
                    )
                    return

                index = int(nums[0])
                chosen = models[index - 1]
                if self.current_case == 3:
                    _key = "anima_model"
                    self.config[_key] = chosen
                    try:
                        self.config.save_config()
                    except Exception:
                        pass
                    yield event.plain_result(
                        f"✅ {self._case_name()} 模型已选择：{chosen}（第 {index}/{len(models)} 个）"
                    )
                    return

                if self.current_case == 4:
                    self.config["style_lora"] = chosen
                    try:
                        self.config.save_config()
                    except Exception:
                        pass
                    _m = self._style_manifest()
                    _info = _m.get(chosen) or {}
                    yield event.plain_result(
                        f"✅ 已选择风格 LoRA：{_info.get('name') or chosen}"
                        + (f"\n   {_info.get('desc')}" if _info.get('desc') else "")
                    )
                    return

                if self.current_case == 2:
                    self.config["comfy_model"] = chosen
                    try:
                        self.config.save_config()
                    except Exception:
                        pass
                    yield event.plain_result(
                        f"✅ COMFY 模型已选择：{chosen}（第 {index}/{len(models)} 个）\n"
                        "（ComfyUI 出图模块正在接入，接入后即可使用）"
                    )
                    return
                selected = chosen.split(" [")[0].strip()
                if await self._set_model(selected):
                    yield event.plain_result(
                        f"✅ 模型已切换为：{selected}（第 {index}/{len(models)} 个）"
                    )
                else:
                    yield event.plain_result("⚠️ 切换模型失败，请检查 WebUI 状态")
                return

            # ---- 兜底 ----
            yield event.plain_result(
                "用法：\n"
                "· /sd select case 1-7 → 选择 AI 类别\n"
                "· /sd select model → 列出当前类别模型\n"
                "· /sd select model <编号> → 选择模型"
            )
        except Exception as e:
            logger.error(f"选择流程失败: {e}")
            yield event.plain_result("❌ 操作失败，请检查日志")

    # ================= ComfyUI 可用性保障 =================
    async def _tcp_ok(self, host: str, port: int, timeout: float = 2.0) -> bool:
        try:
            r, w = await asyncio.wait_for(asyncio.open_connection(host, port), timeout=timeout)
            w.close()
            return True
        except Exception:
            return False

    async def _ensure_comfy_running(self) -> tuple[bool, str]:
        """确认 ComfyUI 在线；不在线则尝试自动拉起。返回 (是否可用, 提示信息)"""
        if await self._tcp_ok("127.0.0.1", 8188):
            return True, ""
        if not self.config.get("comfy_autostart", True):
            return False, "ComfyUI 未运行（自动启动已在配置中关闭）"
        exe = self.config.get("comfy_python", r"C:\ComfyUI\ComfyUI_windows_portable\python_embeded\python.exe")
        cwd = self.config.get("comfy_dir", r"C:\ComfyUI\ComfyUI_windows_portable")
        if not os.path.exists(exe):
            return False, f"ComfyUI 未运行，且找不到启动器：{exe}"
        logger.info("[ComfyUI] 未运行，尝试自动启动...")
        try:
            import subprocess
            flags = 0x08000000 if os.name == "nt" else 0
            logf = open(r"D:\LongJiang\logs\comfy_run.log", "ab")
            _env = dict(os.environ)
            _env["PYTHONIOENCODING"] = "utf-8"   # 防止自定义节点打印 emoji 时 GBK 编码崩溃
            _env["PYTHONUTF8"] = "1"
            _cmd = [exe, "-s", "ComfyUI\\main.py", "--listen", "127.0.0.1",
                    "--port", "8188", "--disable-auto-launch"]
            _outdir = str(getattr(self, "comfy_output_dir", "") or "").strip()
            if _outdir:
                os.makedirs(_outdir, exist_ok=True)
                _cmd.append(f"--output-directory={_outdir}")
            subprocess.Popen(
                _cmd,
                cwd=cwd, stdout=logf, stderr=logf, creationflags=flags, env=_env,
            )
        except Exception as e:
            return False, f"ComfyUI 自动启动失败：{e}"
        for _ in range(40):          # 最多等 120 秒
            await asyncio.sleep(3)
            if await self._tcp_ok("127.0.0.1", 8188):
                logger.info("[ComfyUI] 自动启动成功")
                return True, ""
        return False, "ComfyUI 自动启动超时（120 秒内未监听 8188），请检查日志"

    # ================= 生成期间 CPU 播报 =================
    def _cpu_percent(self, interval: float | None = None) -> float:
        """interval=None 为非阻塞（首次必为 0）；传 0.2~0.5 才是真实采样"""
        try:
            if psutil is not None:
                return float(psutil.cpu_percent(interval=interval))
        except Exception:
            pass
        return -1.0

    async def _send_text_any(self, event, text: str) -> bool:
        """跨平台发送纯文本：优先 context.send_message，失败再退回 event.send"""
        try:
            chain = MessageChain([Plain(text)])
        except Exception:
            chain = text
        try:
            await self.context.send_message(event.unified_msg_origin, chain)
            return True
        except Exception as e:
            logger.debug(f"[播报] context 发送失败: {e}")
        try:
            await event.send(chain)
            return True
        except Exception as e:
            logger.warning(f"[播报] event 发送失败: {e}")
        return False

    async def _cpu_reporter_loop(self, event, stop_evt: asyncio.Event, interval: float):
        """每 interval 秒播报一次 CPU 占用，直到 stop_evt 被置位"""
        first = True
        while not stop_evt.is_set():
            # 阻塞 0.25s 采样，放到线程里避免卡住事件循环
            cpu = await asyncio.to_thread(self._cpu_percent, 0.25)
            if cpu >= 0:
                try:
                    tag = "开始生成" if first else "生成中"
                    gpu = await asyncio.to_thread(self._gpu_stats)
                    text = f"🖥 {tag}｜CPU 总占用：{cpu:.0f}%"
                    if gpu:
                        text += f"｜🎮 GPU：{gpu}"
                    ok = await self._send_text_any(event, text)
                    if ok:
                        logger.info(f"[CPU播报] 已发送: {text}")
                        first = False
                    else:
                        logger.warning("[CPU播报] 平台不支持中途发消息，停止播报")
                        return
                except Exception as e:
                    logger.warning(f"[CPU播报] 发送失败: {e}")
                    return
            try:
                await asyncio.wait_for(stop_evt.wait(), timeout=interval)
                return
            except asyncio.TimeoutError:
                pass

    def _gpu_stats(self) -> str:
        """返回 GPU 占用与显存，如 '32%（4.1/16.0GB）'；不可用时返回空串"""
        try:
            import subprocess
            out = subprocess.run(
                ["nvidia-smi", "--query-gpu=utilization.gpu,memory.used,memory.total",
                 "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=3,
                creationflags=0x08000000 if os.name == "nt" else 0,
            ).stdout.strip().splitlines()
            if not out:
                return ""
            util, used, total = [x.strip() for x in out[0].split(",")]
            return f"{util}%（{float(used)/1024:.1f}/{float(total)/1024:.1f}GB）"
        except Exception:
            return ""

    def _start_cpu_reporter(self, event):
        """启动播报协程，返回 (task, stop_event)；关闭时用 _stop_cpu_reporter"""
        if not self.config.get("enable_cpu_report", True):
            return None, None
        try:
            interval = float(self.config.get("cpu_report_interval", 5) or 5)
        except Exception:
            interval = 5.0
        stop_evt = asyncio.Event()
        task = asyncio.create_task(self._cpu_reporter_loop(event, stop_evt, interval))
        logger.info(f"[CPU播报] 启动，间隔 {interval}s")
        return task, stop_evt

    async def _stop_cpu_reporter(self, handle) -> None:
        task, stop_evt = handle or (None, None)
        if stop_evt is not None:
            stop_evt.set()
        if task is not None:
            try:
                await asyncio.wait_for(task, timeout=3)
            except Exception:
                task.cancel()

    # ================= ComfyUI 出图（KREA / ANIMA） =================
    def _flux3d_lora_list(self) -> list:
        """返回 [(lora文件名, 权重), ...]；兼容旧的单值配置"""
        try:
            raw = self.config.get("flux3d_loras")
            if isinstance(raw, str):
                raw = [x.strip() for x in raw.split(",") if x.strip()]
            if raw:
                st = float(self.config.get("flux3d_lora_strength", 0.75) or 0.75)
                return [(str(x).strip(), st) for x in raw if str(x).strip()]
            single = (self.config.get("flux3d_lora") or "").strip()
            st = float(self.config.get("flux3d_lora_strength", 0.75) or 0.75)
            if single and single.lower() != "none":
                return [(single, st)]
            return []
        except Exception:
            return []

    def _krea_lora_list(self) -> list:
        """Krea-2 官方 LoRA 列表，配置格式：name:weight, name2:weight2"""
        try:
            raw = str(self.config.get("krea_loras") or "").strip()
            if not raw:
                return []
            out = []
            for item in raw.split(","):
                item = item.strip()
                if not item:
                    continue
                if ":" in item:
                    nm, w = item.rsplit(":", 1)
                    out.append((nm.strip(), float(w)))
                else:
                    out.append((item, 0.6))
            return out
        except Exception:
            return []


    def _real_lora_list(self):
        """现实/风景预设的 LoRA 链"""
        raw = str(self.config.get("real_loras") or "").strip()
        if not raw:
            raw = ("Krea2_Beautiful.safetensors:0.8, Krea2_DetailDoF.safetensors:0.5, "
                   "V67_Krea2_Aesthetic.safetensors:0.22")
        out = []
        for part in raw.split(","):
            part = part.strip()
            if ":" not in part:
                continue
            name, _, wt = part.rpartition(":")
            try:
                out.append((name.strip(), float(wt)))
            except Exception:
                continue
        return out

    def _comfy_profile(self, case: int) -> dict:
        """返回该类别对应的 ComfyUI 模型组合"""
        if case == 2:
            return {
                "name": "COMFY",
                "ckpt": self.config.get("comfy_model") or "waiIllustriousSDXL_v170.safetensors",
                "is_sdxl_ckpt": True,
                "base_w": 1024, "base_h": 1024,
            }
        if case == 4:
            # STYLE：SDXL 底模 + 你训练的风格 LoRA
            return {
                "name": "STYLE",
                "ckpt": self.config.get("style_ckpt") or "NovaAnimeXL-IL-v19.safetensors",
                "is_sdxl_ckpt": True,
                "is_style": True,
                "loras": self._style_lora_list(),
                "base_w": 1024, "base_h": 576,
            }
        if case == 8:
            # DUSK：固定 SDXL 底模 + 固定黄昏逆光风格，无模型可选
            return {
                "name": "DUSK",
                "ckpt": self.config.get("dusk_ckpt") or "NovaAnimeXL-IL-v19.safetensors",
                "is_sdxl_ckpt": True,
                "is_dusk": True,
                "base_w": 1024, "base_h": 576,
            }
        if case == 9:
            # REAL：现实/风景，复用 Krea2 管线 + 风景 LoRA 预设
            _prof = self._comfy_profile(5)
            _prof["name"] = "REAL"
            _prof["loras"] = self._real_lora_list()
            return _prof
        if case == 5:
            # KREA：Krea-2 turbo + 白垩光长提示词（可选用 K2EditorialBuilder 出题）
            return {
                "name": "KREA",
                "is_krea3d": True,
                "unet": self.config.get("krea_model") or "krea2_turbo_fp8_scaled.safetensors",
                "clip": self.config.get("krea_te") or "qwen3vl_4b_fp8_scaled.safetensors",
                "clip_type": "krea2",
                "vae": self.config.get("krea_vae") or "qwen_image_vae.safetensors",
                "loras": self._krea_lora_list() or [
                    ("krea2_turbo_lora_rank_64_bf16.safetensors",
                     float(self.config.get("krea_turbo_lora_strength", 0.2) or 0.2))],
                "two_pass": bool(self.config.get("krea_two_pass", True)),
                "base_w": int(self.config.get("krea_base_w", 1024) or 1024),
                "base_h": int(self.config.get("krea_base_h", 576) or 576),
                "editorial": {
                    "enabled": bool(self.config.get("krea_editorial", False)),
                    "seed": int(self.config.get("krea_editorial_seed", 0) or 0),
                    "character": str(self.config.get("krea_editorial_character") or "miku"),
                    "motif": str(self.config.get("krea_editorial_motif") or "k2x_still_section"),
                    "aspect": str(self.config.get("krea_editorial_aspect") or "16:9"),
                },
            }
        if case == 6:
            _loras = self._flux3d_lora_list()
            return {
                "name": "FLUX3D",
                "ckpt": self.config.get("flux3d_ckpt") or "flux1-dev-fp8.safetensors",
                "is_flux_ckpt": True,
                "guidance": float(self.config.get("flux3d_guidance", 3.5) or 3.5),
                "loras": self._flux3d_lora_list(),
                "unet": "flux1-dev-fp8.safetensors",
                "clip_type": "flux",
                "vae": "ae.safetensors",
                "base_w": 1024, "base_h": 1024,
            }
        if case == 7:
            return {
                "name": "FLUX",
                "ckpt": self.config.get("flux_model") or "flux1-dev-fp8.safetensors",
                "is_flux_ckpt": True,
                "guidance": float(self.config.get("flux_guidance", 3.5) or 3.5),
                "lora": self.config.get("flux_lora") or "none",
                "lora_strength": float(self.config.get("flux_lora_strength", 0.8) or 0.8),
                "unet": "flux1-dev-fp8.safetensors",
                "clip_type": "flux",
                "vae": "ae.safetensors",
                "base_w": 1024, "base_h": 1024,
            }
        _lora = str(self.config.get("anima_style_lora") or "").strip()
        _detail = str(self.config.get("anima_detailer_lora") or "").strip()
        _loras = []
        _anima_raw = str(self.config.get("anima_loras") or "").strip()
        if _anima_raw:
            for _item in _anima_raw.split(","):
                _item = _item.strip()
                if not _item:
                    continue
                if ":" in _item:
                    _nm, _w = _item.rsplit(":", 1)
                    try:
                        _loras.append((_nm.strip(), float(_w)))
                    except Exception:
                        _loras.append((_nm.strip(), 0.8))
                else:
                    _loras.append((_item, 0.8))
        if not _loras:
            if _lora and _lora.lower() != "none":
                _loras.append((_lora, float(self.config.get("anima_style_lora_strength", 1.0) or 1.0)))
            if _detail and _detail.lower() != "none":
                _loras.append((_detail, float(self.config.get("anima_detailer_strength", 0.5) or 0.5)))
        return {
            "name": "ANIMA",
            "unet": self.config.get("anima_model") or "anima-turbo-v1.2.safetensors",
            "clip": self.config.get("anima_clip") or "qwen_3_06b_base.safetensors",
            "clip_type": self.config.get("anima_clip_type") or "stable_diffusion",
            "vae": self.config.get("anima_vae") or "qwen_image_vae.safetensors",
            "loras": _loras,
            "base_w": int(self.config.get("anima_base_w", 768) or 768),
            "base_h": int(self.config.get("anima_base_h", 1344) or 1344),
        }

    def _style_lora_dir(self) -> str:
        return self.config.get("style_lora_dir") or r"D:\AITraining\output"

    def _style_manifest(self) -> dict:
        """读取训练控制台写下的 LoRA 清单：{文件名: {name, desc, ...}}"""
        try:
            import json as _json
            p = self.config.get("style_manifest") or r"D:\AITraining\lora_manifest.json"
            if not os.path.exists(p):
                return {}
            data = _json.loads(open(p, encoding="utf-8-sig").read())
            out = {}
            for it in (data if isinstance(data, list) else [data]):
                f = str(it.get("file") or "").strip()
                if f:
                    out[f] = it
            return out
        except Exception:
            return {}

    def _style_lora_models(self) -> list:
        """训练产出的 LoRA 文件名列表（供 /sd select model 使用）"""
        import os as _os
        out = []
        d = self._style_lora_dir()
        if _os.path.isdir(d):
            for fn in sorted(_os.listdir(d)):
                if fn.lower().endswith((".safetensors", ".pt")):
                    out.append(fn)
        return out

    def _style_lora_list(self) -> list:
        """当前选中的风格 LoRA（供工作流串联）"""
        name = str(self.config.get("style_lora") or "").strip()
        if not name or name.lower() == "none":
            return []
        try:
            w = float(self.config.get("style_lora_strength", 0.85) or 0.85)
        except Exception:
            w = 0.85
        return [(name, w)]

    def _seal_generated_file(self, path: str) -> str:
        """图片文件保持为普通 PNG（像素/文件名不变）；把 prompt/workflow 等附带信息加密后嵌入同一 PNG。"""
        try:
            if _cq_crypto is None:
                return path
            flag = self.config.get("encrypt_outputs", True)
            if str(flag).strip().lower() in ("0", "false", "off", "no"):
                return path
            from io import BytesIO as _BytesIO
            from PIL import Image as _PILImage
            with open(path, "rb") as _f:
                raw = _f.read()
            if _cq_crypto.is_encrypted_bytes(raw):
                raw = _cq_crypto.decrypt_bytes(raw)
            if not raw.startswith(b"\x89PNG\r\n\x1a\n"):
                return path
            with _PILImage.open(_BytesIO(raw)) as _im:
                info = {}
                for _k, _v in (_im.info or {}).items():
                    if isinstance(_k, str) and isinstance(_v, str) and _v:
                        info[_k] = _v
            # 与网页“尝试复原”/privacy.py 相同的 CQ1 加密元数据格式；同时保留完整 API 工作流给 转换.bat
            import privacy as _privacy
            _raw_prompt = info.get("prompt") or info.get("workflow") or ""
            _meta = _privacy._extract_comfy(_raw_prompt) if _raw_prompt else None
            _payload = dict(_meta or {})
            if _raw_prompt:
                _payload["workflow"] = _raw_prompt
            if not _payload:
                _payload = {"prompt": "", "negative": "", "model": "", "loras": [], "workflow": _raw_prompt}
            sealed = _cq_crypto.embed_png_cq1(raw, _payload)
            tmp = path + ".sealtmp"
            with open(tmp, "wb") as _f:
                _f.write(sealed)
            os.replace(tmp, path)
            logger.info(f"[加密] {os.path.basename(path)} 的附带信息已加密嵌入（仍为普通 PNG）")
            return path
        except Exception as e:
            logger.warning(f"[加密] 图片附带信息加密失败，保留原图: {e}")
            return path

    def _archive_image(self, path: str) -> str:
        """把 ComfyUI 输出图归档到 D 盘（默认开启），并删除 C 盘原图以省空间"""
        try:
            if not self.config.get("comfy_archive", True):
                return path
            root = self.config.get("comfy_archive_dir") or r"D:\LongJiang\outputs"
            now = _dt.datetime.now()
            day = now.strftime("%Y-%m-%d")
            dst_dir = os.path.join(root, day)
            os.makedirs(dst_dir, exist_ok=True)
            # 关键：ComfyUI 的序号会因为原图被删而重置，必须用时间戳保证唯一
            base = os.path.basename(path)
            stem, ext = os.path.splitext(base)
            ts = now.strftime("%H%M%S")
            dst = os.path.join(dst_dir, f"{ts}_{stem}{ext}")
            n = 1
            while os.path.exists(dst):
                n += 1
                dst = os.path.join(dst_dir, f"{ts}_{stem}_{n}{ext}")
            if os.path.abspath(dst) == os.path.abspath(path):
                return path
            import shutil
            shutil.copy2(path, dst)
            try:
                os.remove(path)      # 删掉 C 盘原图
            except Exception:
                pass
            logger.info(f"[归档] {os.path.basename(path)} -> {dst}")
            return dst
        except Exception as e:
            logger.warning(f"[归档] 失败，使用原路径: {e}")
            return path

    def _dusk_post(self, path: str) -> str:
        """DUSK 风格后期：光晕(Halation) + 暖色调 + 轻微胶片颗粒"""
        try:
            from PIL import Image as _PIL
            import PIL.ImageFilter as _F
            import PIL.ImageChops as _IC
            im = _PIL.open(path).convert("RGB")
            w, h = im.size

            # 高光提取 -> 模糊 -> 叠加，模拟镜头光晕
            bright = im.point(lambda v: 0 if v < 165 else min(255, (v - 165) * 3))
            glow = bright.filter(_F.GaussianBlur(radius=max(2, w // 110)))
            im = _PIL.blend(im, _IC.add(im, glow), 0.30)

            # 暖色调：抬红、压蓝
            r, g, b = im.split()
            r = r.point(lambda v: min(255, int(v * 1.05 + 2)))
            b = b.point(lambda v: max(0, int(v * 0.96)))
            im = _PIL.merge("RGB", (r, g, b))

            # 轻微胶片颗粒
            noise = _PIL.effect_noise((w, h), 14).convert("L")
            grain = _PIL.merge("RGB", (noise, noise, noise))
            im = _PIL.blend(im, grain, 0.025)

            im.save(path)
            return path
        except Exception as e:
            try:
                logger.warning(f"[DUSK] 后期处理失败，使用原图: {e}")
            except Exception:
                pass
            return path

    def _comfy_output_roots(self) -> list:
        """ComfyUI 可能使用的输出根目录：配置目录、归档目录和旧版默认目录。"""
        roots = []
        for _r in (getattr(self, "comfy_output_dir", ""),
                   self.config.get("comfy_archive_dir"),
                   r"C:\ComfyUI\ComfyUI_windows_portable\ComfyUI\output"):
            _r = str(_r or "").strip()
            if _r and _r not in roots:
                roots.append(_r)
        return roots

    def _locate_comfy_image(self, img: dict) -> str | None:
        """按 ComfyUI 返回的 filename/subfolder 找到实际落盘文件。"""
        img = img or {}
        fn = str(img.get("filename") or "").strip()
        if not fn:
            return None
        sub = str(img.get("subfolder") or "").strip()
        for _root in self._comfy_output_roots():
            _p = os.path.join(_root, sub, fn)
            if os.path.isfile(_p):
                return _p
        return None

    async def _wait_comfy_images(self, entry: dict, wait_s: float = 8.0) -> list:
        """历史已 success 时，SaveImage 的文件可能稍晚才可见；短暂等待再判失败。"""
        imgs = []
        for _node in (entry.get("outputs") or {}).values():
            imgs.extend(_node.get("images") or [])
        if not imgs:
            return []
        end = _time.time() + wait_s
        while True:
            found = []
            for _img in imgs:
                _p = self._locate_comfy_image(_img)
                if _p:
                    found.append(_p)
            if found or _time.time() >= end:
                return found
            await asyncio.sleep(0.4)

    async def _comfy_submit(self, wf: dict) -> str | None:
        """把工作流提交给 ComfyUI 并等待结果，返回本地图片路径"""
        import uuid as _uuid
        await self.ensure_session()
        client_id = _uuid.uuid4().hex
        async with self.session.post(
            f"{self.comfy_url}/prompt", json={"prompt": wf, "client_id": client_id},
            timeout=aiohttp.ClientTimeout(total=120),
        ) as resp:
            if resp.status != 200:
                raise ValueError(f"ComfyUI 提交失败 HTTP {resp.status}: {await resp.text()}")
            ret = await resp.json()
        pid = ret.get("prompt_id")
        if not pid:
            raise ValueError(f"ComfyUI 未返回 prompt_id: {ret}")

        deadline = _time.time() + 900
        while _time.time() < deadline:
            await asyncio.sleep(2)
            async with self.session.get(f"{self.comfy_url}/history/{pid}",
                                        timeout=aiohttp.ClientTimeout(total=30)) as resp:
                hist = await resp.json()
            if pid not in hist:
                continue
            entry = hist[pid]
            st = entry.get("status", {})
            if st.get("status_str") != "success":
                raise ValueError(f"ComfyUI 执行失败: {str(st.get('messages'))[:300]}")
            paths = await self._wait_comfy_images(entry)
            if paths:
                _out = self._archive_image(paths[0])
                if int(getattr(self, "_gen_case", 0) or 0) == 3 and bool(self.config.get("anima_sharpen", False)):
                    _out = self._anima_sharpen(_out)
                if int(getattr(self, "_gen_case", 0) or 0) == 8 and not getattr(self, "_dusk_fx_done", False):
                    _out = self._dusk_post(_out)
                return _out
            raise ValueError("ComfyUI 完成但没有找到输出图片")
        raise TimeoutError("ComfyUI 生成超时")

    async def _comfy_txt2img(self, prof: dict, positive: str, width: int, height: int,
                             steps: int, cfg: float = 1.0,
                             negative: str = "") -> str | None:
        """调用 ComfyUI 生成图片，返回本地文件路径"""
        import uuid as _uuid
        try:
            _gs_seed = int(self.config.get("global_seed") or 0)
        except Exception:
            _gs_seed = 0
        seed = _gs_seed if _gs_seed > 0 else (int(_time.time() * 1000) % 1000000000)
        logger.info(f"[种子] seed={seed}（/sd seed {seed} 可复刻）")
        if prof.get("is_sdxl_ckpt") and prof.get("is_dusk") and self.config.get("dusk_use_bokeh", True):
            # ===== DUSK 专业链路：SDXL -> 深度图 -> 真实景深 -> 光学拟真 =====
            wf = {
                "1": {"class_type": "CheckpointLoaderSimple",
                      "inputs": {"ckpt_name": prof["ckpt"]}},
                "2": {"class_type": "CLIPTextEncode",
                      "inputs": {"text": positive, "clip": ["1", 1]}},
                "3": {"class_type": "CLIPTextEncode",
                      "inputs": {"text": negative or "lowres, worst quality, blurry, watermark, text",
                                 "clip": ["1", 1]}},
                "4": {"class_type": "EmptyLatentImage",
                      "inputs": {"width": width, "height": height, "batch_size": 1}},
                "5": {"class_type": "KSampler", "inputs": {
                    "model": ["1", 0], "positive": ["2", 0], "negative": ["3", 0],
                    "latent_image": ["4", 0], "seed": seed,
                    "steps": steps, "cfg": 6.0,
                    "sampler_name": "dpmpp_2m", "scheduler": "karras", "denoise": 1.0}},
                "6": {"class_type": "VAEDecode", "inputs": {"samples": ["5", 0], "vae": ["1", 2]}},
                # 深度估计
                "7": {"class_type": "DownloadAndLoadDepthAnythingV2Model",
                      "inputs": {
                          "model": self.config.get("dusk_depth_model")
                                   or "depth_anything_v2_vitl_fp32.safetensors",
                          "precision": "auto"}},
                "8": {"class_type": "DepthAnything_V2",
                      "inputs": {"da_model": ["7", 0], "images": ["6", 0]}},
                # 真实景深（温和：主体清晰、背景自然虚化）
                "9": {"class_type": "RealisticBokehDOF", "inputs": {
                    "image": ["6", 0], "depth_map": ["8", 0],
                    "bokeh_shape": "disk", "focus_mode": "auto: nearest",
                    "focus_depth": 0.5, "focus_range": 0.75, "focus_transition": 0.40,
                    "f_stop": 8.0, "focal_length_mm": 50.0, "sensor_width_mm": 36.0,
                    "blur_scale": 0.60, "max_blur_px": 10, "quality_layers": 10,
                    "blur_model": "physical", "focus_spread": 1.0,
                    "depth_invert": False, "depth_mode": "inverse (disparity)",
                    "near_distance_m": 0.3, "far_distance_m": 20.0,
                    "linear_light": True, "highlight_bloom": False,
                    "chromatic_aberration": False, "catseye": False}},
                # 光学拟真：轻 halation + 大气 + 暗角 + 颗粒
                "10": {"class_type": "OpticalRealism", "inputs": {
                    "image": ["9", 0], "depth_map": ["8", 0],
                    "lens_distortion": -0.003, "color_temperature": 0.005, "tint": -0.005,
                    "atmosphere_enabled": True, "haze_strength": 0.04, "lift_blacks": 0.02,
                    "depth_offset": 0.0, "f_stop": "Manual", "dof_intensity": 0.0,
                    "dof_auto_focus": True, "dof_sharpness_radius": 0.35,
                    "dof_focus_point": 0.0, "light_wrap_strength": 0.08,
                    "promist_strength": 0.008, "halation_strength": 0.02,
                    "chromatic_aberration": 0.0003, "vignette_intensity": 0.05,
                    "grain_power": 0.006, "monochrome_grain": True,
                    "highlight_rolloff": 0.02}},
            }
            if self.config.get("dusk_use_facedetailer", True):
                # 第二遍：FaceDetailer 局部重绘脸部（低 denoise，不动构图）
                wf["12"] = {"class_type": "ONNXDetectorProvider",
                            "inputs": {"model_name": self.config.get("dusk_face_detector")
                                        or "face_yolov8m.onnx"}}
                wf["13"] = {"class_type": "FaceDetailer", "inputs": {
                    "image": ["10", 0],
                    "model": ["1", 0], "clip": ["1", 1], "vae": ["1", 2],
                    "positive": ["2", 0], "negative": ["3", 0],
                    "bbox_detector": ["12", 0],
                    "guide_size": 512.0, "guide_size_for": True, "max_size": 1024.0,
                    "seed": seed, "steps": 20, "cfg": 6.0,
                    "sampler_name": "dpmpp_2m", "scheduler": "karras",
                    "denoise": 0.25, "feather": 5, "noise_mask": True,
                    "force_inpaint": True, "bbox_threshold": 0.5,
                    "bbox_dilation": 10, "bbox_crop_factor": 3.0,
                    "sam_detection_hint": "center-1", "sam_dilation": 0,
                    "sam_threshold": 0.93, "sam_bbox_expansion": 0,
                    "sam_mask_hint_threshold": 0.7,
                    "sam_mask_hint_use_negative": "False",
                    "drop_size": 10, "wildcard": "", "cycle": 1}}
                wf["14"] = {"class_type": "SaveImage",
                            "inputs": {"images": ["13", 0], "filename_prefix": "%year%-%month%-%day%/sdgen_dusk"}}
            else:
                wf["11"] = {"class_type": "SaveImage",
                            "inputs": {"images": ["10", 0], "filename_prefix": "%year%-%month%-%day%/sdgen_dusk"}}
            # 特效强度：gentle=自然克制；full=全部插件拉满（bloom/halation/色散/猫眼）
            _fx = str(self.config.get("dusk_fx_level") or "gentle").lower()
            if _fx == "full":
                wf["9"]["inputs"].update({
                    "focus_mode": "auto: nearest",
                    "focus_range": 0.26, "focus_transition": 0.16, "f_stop": 2.0,
                    "focal_length_mm": 85.0, "blur_scale": 1.0, "max_blur_px": 40,
                    "quality_layers": 12, "highlight_bloom": True,
                    "bloom_threshold": 0.72, "bloom_gain": 3.5,
                    "chromatic_aberration": True, "ca_amount": 0.28,
                    "catseye": True, "catseye_strength": 0.6,
                    "bokeh_shape": "disk",
                })
                wf["10"]["inputs"].update({
                    "color_temperature": 0.03, "haze_strength": 0.20,
                    "light_wrap_strength": 0.28, "promist_strength": 0.05,
                    "halation_strength": 0.12, "chromatic_aberration": 0.001,
                    "vignette_intensity": 0.10, "grain_power": 0.012,
                    "highlight_rolloff": 0.05,
                })
            self._dusk_fx_done = True
            await self.ensure_session()
            return await self._comfy_submit(wf)

        if prof.get("is_sdxl_ckpt"):
            wf = {
                "1": {"class_type": "CheckpointLoaderSimple",
                      "inputs": {"ckpt_name": prof["ckpt"]}},
                "2": {"class_type": "CLIPTextEncode",
                      "inputs": {"text": positive, "clip": ["1", 1]}},
                "3": {"class_type": "CLIPTextEncode",
                      "inputs": {"text": negative or "lowres, worst quality, blurry, watermark, text",
                                 "clip": ["1", 1]}},
                "4": {"class_type": "EmptyLatentImage",
                      "inputs": {"width": width, "height": height, "batch_size": 1}},
                "5": {"class_type": "KSampler", "inputs": {
                    "model": ["1", 0], "positive": ["2", 0], "negative": ["3", 0],
                    "latent_image": ["4", 0], "seed": seed,
                    "steps": steps, "cfg": 6.5,
                    "sampler_name": "dpmpp_2m", "scheduler": "karras", "denoise": 1.0}},
                "6": {"class_type": "VAEDecode", "inputs": {"samples": ["5", 0], "vae": ["1", 2]}},
                "7": {"class_type": "SaveImage",
                      "inputs": {"images": ["6", 0], "filename_prefix": "%year%-%month%-%day%/sdgen_style"}},
            }
            # STYLE 类别：串联训练出的风格 LoRA
            _stage = 50
            _msrc = ["1", 0]
            for _item in (prof.get("loras") or []):
                try:
                    _ln, _lw = _item[0], float(_item[1])
                except Exception:
                    continue
                _ln = str(_ln).strip()
                if not _ln or _ln.lower() == "none":
                    continue
                wf[str(_stage)] = {"class_type": "LoraLoaderModelOnly",
                                   "inputs": {"model": _msrc, "lora_name": _ln,
                                              "strength_model": _lw}}
                _msrc = [str(_stage), 0]
                _stage += 1
            if _msrc != ["1", 0]:
                wf["5"]["inputs"]["model"] = _msrc
            await self.ensure_session()
            return await self._comfy_submit(wf)

        if prof.get("is_krea3d"):
            wf = {
                "1": {"class_type": "UNETLoader",
                      "inputs": {"unet_name": str(prof.get("unet") or prof.get("ckpt") or ""),
                                 "weight_dtype": "default"}},
                "2": {"class_type": "CLIPLoader",
                      "inputs": {"clip_name": prof["clip"], "type": prof["clip_type"]}},
                "3": {"class_type": "VAELoader", "inputs": {"vae_name": prof["vae"]}},
                "4": {"class_type": "CLIPTextEncode", "inputs": {"text": positive, "clip": ["2", 0]}},
                "5": {"class_type": "CLIPTextEncode", "inputs": {"text": negative or "", "clip": ["2", 0]}},
                "6": {"class_type": "EmptySD3LatentImage",
                      "inputs": {"width": width, "height": height, "batch_size": 1}},
            }
            _pos = ["4", 0]
            _ed = prof.get("editorial") or {}
            if _ed.get("enabled"):
                # 白垩光出题：母题长词 + 你的提示词 + 风格后缀（各自编码后条件拼接）
                try:
                    wf["100"] = {"class_type": "K2EditorialBuilder", "inputs": {
                        "随机种子": int(_ed.get("seed") or 0),
                        "每次重随机": False,
                        "角色": str(_ed.get("character") or "miku"),
                        "母题": str(_ed.get("motif") or "k2x_still_section"),
                        "画幅": str(_ed.get("aspect") or "16:9"),
                    }}
                    wf["4"]["inputs"]["text"] = ["100", 0]
                    _chain = [["4", 0]]
                    _node_n = 110
                    if (positive or "").strip():
                        wf[str(_node_n)] = {"class_type": "CLIPTextEncode",
                                            "inputs": {"text": positive, "clip": ["2", 0]}}
                        _chain.append([str(_node_n), 0])
                        _node_n += 1
                    _sfx3 = str(self._suffix_cfg("krea_style_suffix", KREA_STYLE_SUFFIX)).strip()
                    if _sfx3:
                        wf[str(_node_n)] = {"class_type": "CLIPTextEncode",
                                            "inputs": {"text": _sfx3, "clip": ["2", 0]}}
                        _chain.append([str(_node_n), 0])
                        _node_n += 1
                    _acc = _chain[0]
                    for _idx in range(1, len(_chain)):
                        wf[str(_node_n)] = {"class_type": "ConditioningConcat",
                                            "inputs": {"conditioning_to": _acc,
                                                       "conditioning_from": _chain[_idx]}}
                        _acc = [str(_node_n), 0]
                        _node_n += 1
                    _pos = _acc
                except Exception as _e:
                    logger.warning(f"[KREA] 白垩光节点接入失败: {_e}")
                    _pos = ["4", 0]

            _prev = ["1", 0]
            _stage = 20
            for _item in (prof.get("loras") or []):
                try:
                    _ln, _lw = _item[0], float(_item[1])
                except Exception:
                    continue
                wf[str(_stage)] = {"class_type": "LoraLoaderModelOnly",
                                   "inputs": {"model": _prev, "lora_name": str(_ln).strip(),
                                              "strength_model": _lw}}
                _prev = [str(_stage), 0]
                _stage += 1
            wf["7"] = {"class_type": "KSampler", "inputs": {
                "model": _prev, "positive": _pos, "negative": ["5", 0],
                "latent_image": ["6", 0], "seed": seed,
                "steps": steps, "cfg": 1.0,
                "sampler_name": str(self.config.get("krea_sampler") or "er_sde"),
                "scheduler": str(self.config.get("krea_scheduler") or "simple"),
                "denoise": 1.0}}
            _dec_src = ["7", 0]
            if prof.get("two_pass"):
                # 两段式电影精修：第一遍 8 步 er_sde → 放大 1.5x → 4 步 euler denoise 0.3
                wf["30"] = {"class_type": "LatentUpscaleBy", "inputs": {
                    "samples": ["7", 0], "upscale_method": "bicubic",
                    "scale_by": float(self.config.get("krea_upscale", 1.5) or 1.5)}}
                wf["31"] = {"class_type": "KSampler", "inputs": {
                    "model": _prev, "positive": _pos, "negative": ["5", 0],
                    "latent_image": ["30", 0], "seed": seed,
                    "steps": int(self.config.get("krea_refine_steps", 4) or 4),
                    "cfg": 1.0,
                    "sampler_name": "euler", "scheduler": "simple",
                    "denoise": float(self.config.get("krea_refine_denoise", 0.3) or 0.3)}}
                _dec_src = ["31", 0]
                if self.config.get("krea_third_pass", False):
                    # 第三段：再放大 1.25x，4 步 euler denoise 0.28，压细发丝
                    wf["32"] = {"class_type": "LatentUpscaleBy", "inputs": {
                        "samples": ["31", 0], "upscale_method": "bicubic",
                        "scale_by": float(self.config.get("krea_third_upscale", 1.25) or 1.25)}}
                    wf["33"] = {"class_type": "KSampler", "inputs": {
                        "model": _prev, "positive": _pos, "negative": ["5", 0],
                        "latent_image": ["32", 0], "seed": seed,
                        "steps": int(self.config.get("krea_third_steps", 4) or 4),
                        "cfg": 1.0,
                        "sampler_name": "euler", "scheduler": "simple",
                        "denoise": float(self.config.get("krea_third_denoise", 0.28) or 0.28)}}
                    _dec_src = ["33", 0]
            wf["8"] = {"class_type": "VAEDecode", "inputs": {"samples": _dec_src, "vae": ["3", 0]}}
            _img_src = ["8", 0]
            if self.config.get("krea_optical", True):
                # 电影级后期：深度图 + OpticalRealism（halation/promist/颗粒/暗角）
                try:
                    wf["41"] = {"class_type": "DownloadAndLoadDepthAnythingV2Model",
                                "inputs": {"model": str(self.config.get("dusk_depth_model")
                                                       or "depth_anything_v2_vitl_fp32.safetensors"),
                                           "precision": "auto"}}
                    wf["42"] = {"class_type": "DepthAnything_V2",
                                "inputs": {"da_model": ["41", 0], "images": ["8", 0]}}
                    wf["40"] = {"class_type": "OpticalRealism", "inputs": {
                        "image": ["8", 0], "depth_map": ["42", 0],
                        "lens_distortion": -0.004,
                        "color_temperature": float(self.config.get("krea_optical_temp", 0.012) or 0.012),
                        "tint": -0.005, "atmosphere_enabled": True, "haze_strength": 0.06,
                        "lift_blacks": 0.02, "depth_offset": 0.0, "f_stop": "Manual",
                        "dof_intensity": float(self.config.get("krea_optical_dof", 0.0) or 0.0),
                        "dof_auto_focus": True, "dof_sharpness_radius": 0.35,
                        "dof_focus_point": 0.0, "light_wrap_strength": 0.24,
                        "promist_strength": float(self.config.get("krea_optical_promist", 0.035) or 0.035),
                        "halation_strength": float(self.config.get("krea_optical_halation", 0.05) or 0.05),
                        "chromatic_aberration": 0.0008,
                        "vignette_intensity": float(self.config.get("krea_optical_vignette", 0.06) or 0.06),
                        "grain_power": float(self.config.get("krea_optical_grain", 0.008) or 0.008),
                        "monochrome_grain": True, "highlight_rolloff": 0.03}}
                    _img_src = ["40", 0]
                except Exception as _e:
                    logger.warning(f"[KREA] 电影后期接入失败: {_e}")
            wf["9"] = {"class_type": "SaveImage",
                       "inputs": {"images": _img_src, "filename_prefix": "%year%-%month%-%day%/sdgen_krea"}}
            await self.ensure_session()
            return await self._comfy_submit(wf)

        if prof.get("is_flux_ckpt"):
            guidance = float(prof.get("guidance") or 3.5)
            wf = {
                "1": {"class_type": "CheckpointLoaderSimple",
                      "inputs": {"ckpt_name": prof["ckpt"]}},
                "2": {"class_type": "CLIPTextEncode",
                      "inputs": {"text": positive, "clip": ["1", 1]}},
                "3": {"class_type": "FluxGuidance",
                      "inputs": {"conditioning": ["2", 0], "guidance": guidance}},
                "4": {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["2", 0]}},
                "5": {"class_type": "EmptySD3LatentImage",
                      "inputs": {"width": width, "height": height, "batch_size": 1}},
                "6": {"class_type": "KSampler", "inputs": {
                    "model": ["1", 0], "positive": ["3", 0], "negative": ["4", 0],
                    "latent_image": ["5", 0], "seed": seed,
                    "steps": steps, "cfg": 1.0,
                    "sampler_name": str(self.config.get("krea_sampler") or "er_sde"), "scheduler": "simple", "denoise": 1.0}},
                "7": {"class_type": "VAEDecode",
                      "inputs": {"samples": ["6", 0], "vae": ["1", 2]}},
                "8": {"class_type": "SaveImage",
                      "inputs": {"images": ["7", 0], "filename_prefix": "%year%-%month%-%day%/sdgen_flux3d"}},
            }
            # 串联多个 LoRA（支持 case 4 多选）
            _loras = prof.get("loras") or []
            if not _loras:
                _l = (prof.get("lora") or "").strip()
                if _l and _l.lower() != "none":
                    _loras = [(_l, float(prof.get("lora_strength") or 0.75))]
            _stage = 20
            _prev = ["1", 0]
            for item in _loras:
                try:
                    if isinstance(item, (list, tuple)):
                        _ln, _lw = item[0], float(item[1])
                    else:
                        _ln, _lw = str(item), float(prof.get("lora_strength") or 0.75)
                except Exception:
                    continue
                _ln = str(_ln).strip()
                if not _ln or _ln.lower() == "none":
                    continue
                _node = str(_stage)
                wf[_node] = {"class_type": "LoraLoaderModelOnly",
                             "inputs": {"model": _prev, "lora_name": _ln,
                                        "strength_model": _lw}}
                _prev = [_node, 0]
                _stage += 1
            if _prev != ["1", 0]:
                wf["6"]["inputs"]["model"] = _prev
            await self.ensure_session()
            return await self._comfy_submit(wf)

        if prof.get("is_flux"):
            guidance = float(prof.get("guidance") or 3.5)
            wf = {
                "1": {"class_type": "UNETLoader",
                      "inputs": {"unet_name": str(prof.get("unet") or prof.get("ckpt") or ""), "weight_dtype": "default"}},
                "2": {"class_type": "DualCLIPLoader",
                      "inputs": {"clip_name1": prof["clip"], "clip_name2": prof["clip2"],
                                 "type": "flux"}},
                "3": {"class_type": "VAELoader", "inputs": {"vae_name": prof["vae"]}},
                "4": {"class_type": "CLIPTextEncode",
                      "inputs": {"text": positive, "clip": ["2", 0]}},
                "4g": {"class_type": "FluxGuidance",
                       "inputs": {"conditioning": ["4", 0], "guidance": guidance}},
                "5": {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["4", 0]}},
                "6": {"class_type": "EmptySD3LatentImage",
                      "inputs": {"width": width, "height": height, "batch_size": 1}},
                "7": {"class_type": "KSampler", "inputs": {
                    "model": ["1", 0], "positive": ["4g", 0], "negative": ["5", 0],
                    "latent_image": ["6", 0], "seed": seed,
                    "steps": steps, "cfg": 1.0,
                    "sampler_name": "euler", "scheduler": "simple", "denoise": 1.0}},
                "8": {"class_type": "VAEDecode",
                      "inputs": {"samples": ["7", 0], "vae": ["3", 0]}},
                "9": {"class_type": "SaveImage",
                      "inputs": {"images": ["8", 0], "filename_prefix": "%year%-%month%-%day%/sdgen_flux"}},
            }
            _lora = (prof.get("lora") or "").strip()
            if _lora and _lora.lower() != "none":
                wf["10"] = {"class_type": "LoraLoaderModelOnly",
                            "inputs": {"model": ["1", 0], "lora_name": _lora,
                                       "strength_model": float(prof.get("lora_strength") or 0.8)}}
                wf["7"]["inputs"]["model"] = ["10", 0]
        else:
            wf = {
                "1": {"class_type": "UNETLoader",
                      "inputs": {"unet_name": str(prof.get("unet") or prof.get("ckpt") or ""), "weight_dtype": "default"}},
                "2": {"class_type": "CLIPLoader",
                      "inputs": {"clip_name": prof["clip"], "type": prof["clip_type"]}},
                "3": {"class_type": "VAELoader", "inputs": {"vae_name": prof["vae"]}},
                "4": {"class_type": "CLIPTextEncode", "inputs": {"text": positive, "clip": ["2", 0]}},
                "5": ({"class_type": "CLIPTextEncode",
                       "inputs": {"text": (negative or "") + str(self.config.get("anima_neg_suffix") or ""),
                                  "clip": ["2", 0]}}
                      if cfg > 1.0 else
                      {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["4", 0]}}),
                "6": {"class_type": "EmptyLatentImage",
                      "inputs": {"width": width, "height": height, "batch_size": 1}},
                "7": {"class_type": "KSampler", "inputs": {
                    "model": ["1", 0], "positive": ["4", 0], "negative": ["5", 0],
                    "latent_image": ["6", 0], "seed": seed,
                    "steps": steps, "cfg": cfg,
                    "sampler_name": "euler", "scheduler": "simple", "denoise": 1.0}},
                "8": {"class_type": "VAEDecode", "inputs": {"samples": ["7", 0], "vae": ["3", 0]}},
                "9": {"class_type": "SaveImage",
                      "inputs": {"images": ["8", 0], "filename_prefix": "%year%-%month%-%day%/sdgen_anima"}},
            }
            # ANIMA 风格 LoRA（如鬼针草）
            _stage = 20
            _prev = ["1", 0]
            for _item in (prof.get("loras") or []):
                try:
                    _ln, _lw = str(_item[0]).strip(), float(_item[1])
                except Exception:
                    continue
                if not _ln or _ln.lower() == "none":
                    continue
                wf[str(_stage)] = {"class_type": "LoraLoaderModelOnly",
                                   "inputs": {"model": _prev, "lora_name": _ln,
                                              "strength_model": _lw}}
                _prev = [str(_stage), 0]
                _stage += 1
            if _prev != ["1", 0]:
                wf["7"]["inputs"]["model"] = _prev
        await self.ensure_session()
        client_id = _uuid.uuid4().hex
        async with self.session.post(
            f"{self.comfy_url}/prompt", json={"prompt": wf, "client_id": client_id},
            timeout=aiohttp.ClientTimeout(total=120),
        ) as resp:
            if resp.status != 200:
                raise ValueError(f"ComfyUI 提交失败 HTTP {resp.status}: {await resp.text()}")
            ret = await resp.json()
        pid = ret.get("prompt_id")
        if not pid:
            raise ValueError(f"ComfyUI 未返回 prompt_id: {ret}")

        deadline = _time.time() + 900
        while _time.time() < deadline:
            await asyncio.sleep(2)
            async with self.session.get(f"{self.comfy_url}/history/{pid}",
                                        timeout=aiohttp.ClientTimeout(total=30)) as resp:
                hist = await resp.json()
            if pid not in hist:
                continue
            entry = hist[pid]
            st = entry.get("status", {})
            if st.get("status_str") != "success":
                raise ValueError(f"ComfyUI 执行失败: {str(st.get('messages'))[:300]}")
            paths = await self._wait_comfy_images(entry)
            if paths:
                return self._archive_image(paths[0])
            raise ValueError("ComfyUI 完成但没有找到输出图片")
        raise TimeoutError("ComfyUI 生成超时")

    async def _run_comfy_generate(self, event, case: int, positive: str,
                                  inline_negative: str, verbose: bool):
        """ComfyUI 类别的出图流程"""

        if case in (10, 11):
            yield event.plain_result(
                "🎬 视频/音乐能力的模型与工作流正在安装中：\n"
                "· 视频：Wan2.2（GGUF）/ LTX-Video\n"
                "· 音乐：ACE-Step 1.5\n"
                "装好后这里就能直接出片，当前请先用 1-9 类出图。")
            return
        prof = self._comfy_profile(case)
        self._gen_case = case
        self._gen_state = {"case": case, "engine": "ComfyUI", "start": _time.time()}
        lv = await self._get_quality_level_for_case(case)
        unet_l = str(prof.get("unet") or prof.get("ckpt") or "").lower()
        # ANIMA 系列（miaomiaoHarem_anima12 等）是 8 步蒸馏模型，名字里不一定带 turbo
        is_turbo = ("turbo" in unet_l) or (("anima" in unet_l) and ("base" not in unet_l))
        steps, cfg, scale = 20, 1.0, 1.0      # 默认值，避免分支未命中时报未定义
        if prof.get("is_sdxl_ckpt"):
            if prof.get("is_dusk"):
                # DUSK：SDXL 底模，30 步档、CFG 6.0 更适合逆光氛围
                steps = {1: 24, 2: 30, 3: 36}.get(lv, 30)
                cfg = 6.0
            else:
                # SDXL：20~40 步，cfg 6.5
                steps = {1: 20, 2: 25, 3: 30, 4: 35, 5: 40}.get(lv, 25)
                cfg = 6.5
            scale = 1.0
        elif prof.get("is_flux_ckpt"):
            # FLUX3D（FLUX.1 fp8 一体包）：dev 模型需要更多步
            steps = {1: 16, 2: 22, 3: 28}.get(lv, 22)
            cfg = 1.0
            scale = 1.0
        elif prof.get("is_flux"):
            # FLUX.1：固定 CFG 1.0，靠 FluxGuidance 控制，步数 16/20/25
            steps = {1: 16, 2: 20, 3: 25}.get(lv, 20)
            cfg = 1.0
            scale = 1.0
        elif is_turbo:
            # 蒸馏模型：锁死原生分辨率 + 8 步最稳（放大到 1.25 倍/12 步会崩）
            steps = 6 if lv == 1 else 8
            cfg = 1.0
            scale = 1.0
        _gs = 0
        try:
            _gs = int(self.config.get("global_steps") or 0)
        except Exception:
            _gs = 0
        if _gs > 0:
            steps = _gs
            logger.info(f"[步数] 使用全局覆盖值 {_gs}")

        if not (_gs > 0) and not prof.get("is_flux_ckpt") and not prof.get("is_flux") and "turbo" not in (prof.get("unet") or "").lower():
            # base / aesthetic 等非蒸馏模型：需要更多步数与正常 CFG
            steps = {1: 24, 2: 32, 3: 40}.get(lv, 32)
            cfg = 4.0
            scale = {1: 0.75, 2: 1.0, 3: 1.25}.get(lv, 1.0)
        # ANIMA：CFG 可配置（1.0 最柔和，1.5 负向生效但会变硬）
        if case == 3:
            try:
                cfg = float(self.config.get("anima_cfg", 1.0) or 1.0)
            except Exception:
                cfg = 1.0

        # KREA-2 Turbo 官方参数：8 步、CFG 1.0（多步/高CFG 会过烧）
        if prof.get("is_krea3d"):
            try:
                steps = int(self.config.get("krea_steps", 8) or 8)
            except Exception:
                steps = 8
            try:
                cfg = float(self.config.get("krea_cfg", 1.0) or 1.0)
            except Exception:
                cfg = 1.0

        # 优先使用用户 /sd res 设置的分辨率
        _rkey = {3: "res_anima", 4: "res_style", 5: "res_flux3d", 6: "res_flux",
                 7: "res_dusk"}.get(case, "res_anima")
        _uw = _uh = 0
        # 优先全局分辨率，其次类别级
        _rstr = str(self.config.get("global_res") or self.config.get(_rkey) or "").strip().lower()
        if "x" in _rstr:
            try:
                _a, _b = _rstr.split("x", 1)
                _uw, _uh = int(_a), int(_b)
            except Exception:
                _uw = _uh = 0
        if _uw > 0 and _uh > 0:
            width = max(256, _uw // 16 * 16)
            height = max(256, _uh // 16 * 16)
            res_note = f"（{_rkey}）"
        else:
            width = int(prof["base_w"] * scale) // 16 * 16
            height = int(prof["base_h"] * scale) // 16 * 16
            res_note = "（原生）"
        # KREA：强制使用自己的原生分辨率，忽略全局 /sd res（否则两段式会被压扁）
        if case == 5:
            width = int(prof["base_w"]) // 16 * 16
            height = int(prof["base_h"]) // 16 * 16
            res_note = "（KREA 原生，忽略全局分辨率）"
        if abs(width / prof["base_w"] - 1) > 0.4 or abs(height / prof["base_h"] - 1) > 0.4:
            res_note += " ⚠️偏离原生分辨率较多，画质可能下降"

        # STYLE（case 4）：训练风格 LoRA，风格词用中性画质词
        if case == 4:
            _st = str(self.config.get("style_suffix") or STYLE_SUFFIX).strip()
            if _st and _st.lower() not in (positive or "").lower():
                positive = (positive.rstrip(", ") + ", " + _st).strip(", ")

        # KREA（case 5）：白垩光编辑风格词
        if case == 5:
            _kr = str(self._suffix_cfg("krea_style_suffix", KREA_STYLE_SUFFIX)).strip()
            if _kr and _kr.lower() not in (positive or "").lower():
                positive = (positive.rstrip(", ") + ", " + _kr).strip(", ")

        # DUSK（case 8）：固定黄昏逆光风格词
        if case == 8:
            _dk = str(self._suffix_cfg("dusk_style_suffix", DUSK_STYLE_SUFFIX)).strip()
            if _dk and _dk.lower() not in (positive or "").lower():
                positive = (positive.rstrip(", ") + ", " + _dk).strip(", ")

        # FLUX3D（case 6）追加盲盒/手办风格词
        if case == 6:
            _s3 = str(self._suffix_cfg("flux3d_style_suffix", FLUX3D_STYLE_SUFFIX)).strip()
            if _s3 and _s3.lower() not in (positive or "").lower():
                positive = (positive.rstrip(", ") + ", " + _s3).strip(", ")

        # FLUX（case 7）追加超现实风格锚定词
        if case == 7:
            _fs = str(self._suffix_cfg("flux_style_suffix", FLUX_STYLE_SUFFIX)).strip()
            if _fs and _fs.lower() not in (positive or "").lower():
                positive = (positive.rstrip(", ") + ", " + _fs).strip(", ")

        # ANIMA（case 3）前缀（@4x0style 这类必须放开头）
        if case == 3:
            _pre = str(self.config.get("anima_prompt_prefix") or "").strip()
            if _pre and not (positive or "").lower().startswith(_pre.lower()):
                positive = (_pre.rstrip(", ") + ", " + (positive or "")).strip(", ")

        # ANIMA（case 3）追加风格锚定词（可在配置里覆盖 anima_style_suffix）
        if case == 3:
            _style = str(self._suffix_cfg("anima_style_suffix", ANIMA_STYLE_SUFFIX)).strip()
            if _style and _style.lower() not in (positive or "").lower():
                positive = (positive.rstrip(", ") + ", " + _style).strip(", ")

        if verbose:
            yield event.plain_result(
                f"🎨 {prof['name']} 出图：{prof.get('unet') or prof.get('ckpt') or '?'}\n"
                f"   {width}x{height}{res_note} / {steps} 步 / CFG {cfg} / 档位 {lv}"
            )
        positive = _norm_prompt(self._apply_prompt_fragments(positive))
        logger.info(f"[最终提示词] {positive}")
        self._gen_state = {"case": case, "engine": "ComfyUI", "start": _time.time()}
        try:
            self._last_params[event.unified_msg_origin] = {
                "类别": self._case_name(case),
                "模型": prof.get("ckpt") or prof.get("unet") or "?",
                "尺寸": f"{width}x{height}",
                "步数": steps,
                "CFG": cfg,
                "Guidance": prof.get("guidance", "—"),
                "档位": lv,
                "LoRA": ", ".join(n for n, _w in (prof.get("loras") or [])) or (
                    prof.get("lora") if prof.get("lora") not in (None, "", "none") else "无"),
                "种子": seed,
                "采样器": (prof.get("sampler") or "er_sde" if prof.get("is_krea3d")
                          else "dpmpp_2m/karras" if prof.get("is_sdxl_ckpt") else "euler/simple"),
                "提示词": positive,
            }
        except Exception:
            pass

        _cpu_h = self._start_cpu_reporter(event)
        try:
            ok, why = await self._ensure_comfy_running()
            if not ok:
                yield event.plain_result(f"❌ {prof['name']} 无法出图：{why}")
                return
            _neg_final = self._apply_negative_fragments(
                inline_negative or "lowres, bad anatomy, worst quality, blurry")
            path = await self._comfy_txt2img(
                prof, positive, width, height, steps, cfg, _neg_final)
        except Exception as e:
            logger.error(f"[ComfyUI] 生成失败: {e}")
            yield event.plain_result(f"❌ {prof['name']} 生成失败：{str(e)[:150]}")
            return
        finally:
            await self._stop_cpu_reporter(_cpu_h)
        try:
            path = self._seal_generated_file(path)
            with open(path, "rb") as f:
                b64 = base64.b64encode(f.read()).decode("utf-8")
            yield event.chain_result([Image.fromBase64(b64)])
            if verbose:
                yield event.plain_result("✅ 图像生成成功")
        except Exception as e:
            logger.error(f"[ComfyUI] 回传图片失败: {e}")
            yield event.plain_result("❌ 图片回传失败，请检查日志")

    async def _get_quality_level_for_case(self, case: int) -> int:
        # 优先全局档位，按该类别上限裁剪
        try:
            gl = int(self.config.get("global_quality_level") or 0)
        except Exception:
            gl = 0
        if gl > 0:
            maxlv = 5 if case == 2 else 3
            return max(1, min(gl, maxlv))
        key = {3: "quality_level_anima", 5: "quality_level_krea",
               6: "quality_level_flux"}.get(case, "quality_level_anima")
        try:
            return max(1, min(3, int(self.config.get(key, 2))))
        except Exception:
            return 2

    # ================= 双类别（SD / COMFY）辅助 =================
    def _case_name(self, case=None) -> str:
        """返回类别名称：1=SD，2=COMFY"""
        try:
            return CASE_NAMES.get(int(case or self.current_case), "SD")
        except Exception:
            return "SD"

    async def _scan_dir(self, d: str) -> list:
        """扫描指定目录下的模型文件"""
        out = []
        try:
            if d and os.path.isdir(d):
                for root, _dirs, files in os.walk(d):
                    low_root = root.lower().replace("/", "\\")
                    if any(k in low_root for k in ("text_encoders", "vae", "loras", "clip")):
                        continue
                    for fn in files:
                        if fn.lower().endswith((".safetensors", ".ckpt", ".pt", ".gguf")):
                            out.append(fn)
            else:
                logger.warning(f"模型目录不存在: {d}")
        except Exception as e:
            logger.error(f"扫描模型目录失败 {d}: {e}")
        return sorted(out)

    async def _comfy_list_models(self) -> list:
        """扫描 ComfyUI 的 checkpoints 目录，返回模型文件名列表"""
        out = []
        try:
            d = getattr(self, "comfy_models_dir", "") or ""
            if d and os.path.isdir(d):
                for root, _dirs, files in os.walk(d):
                    for fn in files:
                        if fn.lower().endswith((".safetensors", ".ckpt", ".pt", ".gguf")):
                            out.append(os.path.relpath(os.path.join(root, fn), d))
            else:
                logger.warning(f"ComfyUI 模型目录不存在: {d}")
        except Exception as e:
            logger.error(f"扫描 ComfyUI 模型失败: {e}")
        return sorted(out)

    def _case_dir(self, case=None) -> str:
        """返回该类别对应的模型目录"""
        try:
            c = int(case or self.current_case)
        except Exception:
            c = 1
        if c == 1:
            return getattr(self, "sd_models_dir", "") or ""
        if c == 2:
            return getattr(self, "comfy_models_dir", "") or ""
        if c == 3:
            return getattr(self, "anima_models_dir", "") or ""
        return getattr(self, "flux_models_dir", "") or ""

    def _is_complete(self, name: str, case=None) -> bool:
        """判断模型文件是否已下载完成（体积 >= MIN_MODEL_BYTES）"""
        try:
            c = int(case or self.current_case)
            base = self._case_dir(c)
            if not base:
                return True
            clean = (name or "").split(" [")[0].strip()
            path = os.path.join(base, clean)
            if os.path.exists(path):
                return os.path.getsize(path) >= MIN_MODEL_BYTES
            return True  # 找不到文件时不拦截（例如 A1111 使用别名）
        except Exception:
            return True

    async def _list_models_by_case(self, case=None) -> list:
        """按类别取模型列表：1=SD(A1111 API)，2=COMFY(文件扫描)，均过滤未下完的"""
        try:
            c = int(case or self.current_case)
        except Exception:
            c = 1
        if c == 1:
            raw = await self._get_sd_model_list()
            if not raw:
                # A1111 未启动时：直接扫描模型目录，保证 SD 列表不会空
                # 优先 2026 版 WebUI 的模型目录，其次旧的 aki 目录
                _dirs = [r"D:\stablediffusion_2026Ver\sd_webui_cuda-licyk-windows-20261109\core\models\Stable-diffusion",
                         r"D:\AIModels\sd",
                         r"C:\dev\sd-webui-aki-v4.4\models\Stable-diffusion"]
                _seen = set()
                for _d in _dirs:
                    if not os.path.isdir(_d):
                        continue
                    for _root, _dirs2, _files in os.walk(_d):
                        for _fn in sorted(_files):
                            low = _fn.lower()
                            if not low.endswith((".safetensors", ".ckpt")):
                                continue
                            if low.startswith(("control", "vae", "text_encoder")):
                                continue
                            if _fn in _seen:
                                continue
                            _seen.add(_fn)
                            raw.append(_fn)
                if raw:
                    logger.info(f"[模型] A1111 离线，改用目录扫描，共 {len(raw)} 个")
                    return raw
        elif c == 2:
            raw = await self._comfy_list_models()
        elif c == 3:
            raw = await self._scan_dir(self._case_dir(c))
            _ld = r"D:\AIModels\anima\loras"
            if os.path.isdir(_ld):
                for _fn in sorted(os.listdir(_ld)):
                    if _fn.lower().endswith((".safetensors", ".pt")) and _fn not in raw:
                        raw.append(_fn)
        elif c == 4:
            # STYLE：列出训练产出的 LoRA
            return self._style_lora_models()
        elif c == 9:
            return list(_REAL_PRESETS.keys())
        elif c == 10:
            return ["Wan2.2 5B GGUF", "Wan2.2 14B GGUF", "LTX-Video"]
        elif c == 11:
            return ["ACE-Step 1.5", "Stable Audio Open"]
        elif c == 5:
            # KREA：推荐组合置顶 + 可用 LoRA
            raw = list(_KREA_COMBOS.keys())
            for d in (r"D:\AIModels\flux\loras", r"D:\AIModels\krea\loras"):
                if os.path.isdir(d):
                    for fn in sorted(os.listdir(d)):
                        if fn.lower().endswith((".safetensors", ".pt")) and fn not in raw:
                            raw.append(fn)
            return raw
        elif c == 5:
            raw = []
            for d in (r"D:\AIModels\flux\loras", r"D:\AIModels\krea\loras"):
                if os.path.isdir(d):
                    for fn in sorted(os.listdir(d)):
                        if fn.lower().endswith((".safetensors", ".pt")):
                            raw.append(fn)
        else:
            raw = await self._scan_dir(self._case_dir(c))
        out = []
        for m in raw:
            stem = (m or "").lower()
            if any(b in stem for b in BLOCKED_MODELS):
                logger.debug(f"跳过黑名单模型: {m}")
                continue
            if self._is_complete(m, c):
                out.append(m)
            else:
                logger.debug(f"跳过未下载完成的模型: {m}")
        return out

    async def _yield_model_list(self, event, confirm: str = ""):
        """输出当前类别的模型列表（按质量排名，带评分列）
        confirm: 可选，在列表开头加一行确认（如「已切换到 COMFY 类别」）
        """
        if int(getattr(self, "current_case", 1) or 1) == 5:
            _km = self.config.get("krea_model") or "krea2_turbo_fp8_scaled.safetensors"
            head = f"{confirm}\n" if confirm else ""
            _ed = "开（K2EditorialBuilder 出题）" if self.config.get("krea_editorial", False) else "关（直接用你的提示词）"
            yield event.plain_result(
                head + "🎬 KREA 白垩光（第 4 类）\n"
                f"· 底模：{_km}（Krea-2 turbo，8 步 er_sde）\n"
                "· 文本编码器：qwen3vl_4b_fp8_scaled（type=krea2）\n"
                f"· 白垩光出题：{_ed}\n"
                "· 风格：未来奢华编辑主视觉 / 影棚光 / 高对比\n"
                "\n直接出图：/sd gen <提示词>"
            )
            return

        if int(getattr(self, "current_case", 1) or 1) == 8:
            _dk = self.config.get("dusk_ckpt") or "NovaAnimeXL-IL-v19.safetensors"
            head = f"{confirm}\n" if confirm else ""
            yield event.plain_result(
                head + "🎨 DUSK 黄昏逆光（第 7 类）\n"
                "· 该类别固定风格，没有可选的模型\n"
                f"· 底模：{_dk}（SDXL）\n"
                "· 风格：暖色夕阳 / 逆光轮廓光 / 光斑景深 / 清新二次元\n"
                "\n直接出图：/sd gen <提示词>"
            )
            return

        models = await self._list_models_by_case()
        if not models:
            head = f"{confirm}\n" if confirm else ""
            yield event.plain_result(
                head + f"⚠️ {self._case_name()} 类别下暂无可用模型（可能还在下载中）"
            )
            return
        models = self._ranked_models(models)
        cur = self.config.get("base_model", "")
        cur_comfy = self.config.get("comfy_model", "")
        if self.current_case == 3:
            target = self.config.get("anima_model") or ""
        elif self.current_case == 5:
            target = self.config.get("krea_model") or ""
        elif self.current_case == 6:
            target = self.config.get("flux3d_ckpt") or ""
        elif self.current_case == 7:
            target = self.config.get("flux_model") or ""
        else:
            target = cur_comfy if self.current_case == 2 else cur
        lines = []
        if confirm:
            lines.append(confirm)
        _c = int(getattr(self, "current_case", 1) or 1)
        _HEADS = {
            3: "——————【二次元极强柔系风】————————",
            4: "——————【待定的训练模型（效果中等）】————————",
            5: "——————【二次元最强】————————",
            6: "——————【现实】————————",
            7: "——————【现实】————————",
            8: "——————【二次元】————————",
        }
        _head = _HEADS.get(_c, "——————【二次元/现实】————————")
        lines += [f"🖼️ {self._case_name()} 类别模型（共 {len(models)} 个，按质量排名）", _head, ""]
        for i, mm in enumerate(models, 1):
            rank = self._quality_rank(mm)
            rank_s = f"第{rank}名" if rank else "未评级"
            mark = "✅" if self._model_stem(mm) == self._model_stem(target) else "▫️"
            note = ""
            if self.current_case == 4:
                _m = self._style_manifest()
                _info = _m.get(mm) or {}
                _nm = _info.get("name") or self._model_stem(mm)
                _ds = _info.get("desc") or ""
                note = f"  — {_nm}" + (f"：{_ds}" if _ds else "")
            if self.current_case == 6:
                stem_low = self._model_stem(mm).lower()
                for k, v in LORA_NOTES.items():
                    if k in stem_low:
                        note = f"  — {v}"
                        break
            lines.append(f"{mark} {i}. {mm}  【{rank_s}】{note}")
        if self.current_case == 4:
            _cur = str(self.config.get("style_lora") or "").strip()
            _m = self._style_manifest()
            _ci = _m.get(_cur) or {}
            lines += [
                "",
                f"当前风格 LoRA：{_ci.get('name') or (_cur or '未选择')}",
                "选择：/sd select model <编号>",
                "新增：双击桌面「训练控制台.bat」→ 输入 1 开始训练",
            ]
            yield event.plain_result("\n".join(lines))
            return

        if self.current_case == 6:
            picked = (self.config.get("flux3d_loras") or "").strip()
            # 推荐组合直接输出可复制的命令（编号取自当前列表）
            def _idx_of(*keywords):
                hits = []
                for kw in keywords:
                    for i, m in enumerate(models, 1):
                        if kw.lower() in m.lower() and i not in hits:
                            hits.append(i)
                            break
                return hits

            _combos = [
                ("二次元 Q 版", ["canopus_pixar3d"]),
                ("C4D 场景感", ["canopus_pixar3d", "live3d"]),
                ("手办盲盒", ["blindbox_flux_v2", "canopus_pixar3d"]),
                ("写实人物", ["live3d", "DetailDoF"]),
                ("奶龙角色", ["NAIWA"]),
            ]
            _combo_lines = []
            for _cname, _kws in _combos:
                _ids = _idx_of(*_kws)
                if _ids:
                    _combo_lines.append(
                        "· " + _cname + "：/sd select model "
                        + ",".join(str(x) for x in _ids)
                    )
            lines += ["", "━━━ 推荐组合（可直接复制）━━━"] + _combo_lines + [""]
            lines += [
                f"基座模型：{self.config.get('flux3d_ckpt') or 'flux1-dev-fp8.safetensors'}（按 LoRA 系别自动）",
                f"已选 LoRA：{picked or '未选择'}",
                "选择：/sd select model <编号>（可多选，如 1,2,3）",
            ]
        else:
            lines += [
                "",
                f"当前模型：{target or '未设置'}",
                "选择：/sd select model <编号>",
            ]
        yield event.plain_result("\n".join(lines))

    def _quality_rank(self, model_name: str, case=None):
        """返回该模型在当前类别中的质量名次（1 最好），未评级返回 None"""
        try:
            c = int(case or self.current_case)
        except Exception:
            c = 1
        stem = (self._model_stem(model_name) or "").lower()
        for i, key in enumerate(QUALITY_RANK.get(c, []), 1):
            if str(key).lower() in stem:
                return i
        return None

    def _ranked_models(self, models: list) -> list:
        """排序：推荐组合 > 新模型（有评级）> 新模型（未评级）> 2023 老模型"""
        try:
            rows = []
            for m in models:
                name = str(m)
                low = name.lower()
                if name.startswith("推荐组合"):
                    prio, rank = 0, 0
                elif any(k in low for k in _LEGACY_SD_KEYS):
                    prio, rank = 3, 0
                else:
                    low2 = low.replace(" ", "")
                    hit = None
                    for idx, kw in enumerate(_MODERN_ORDER):
                        if kw in low2:
                            hit = idx
                            break
                    if hit is not None:
                        prio, rank = 1, hit
                    else:
                        r = self._quality_rank(m)
                        prio = 2 if r is None else 1
                        rank = 999 if r is None else 100 + r
                rows.append((prio, rank, name))
            rows.sort(key=lambda x: (x[0], x[1], x[2]))
            return [m for _p, _r, m in rows]
        except Exception:
            return models

    @staticmethod
    def _model_stem(name: str) -> str:
        """把模型名归一化，便于比较当前模型"""
        n = (name or "").split(" [")[0].strip()
        low = n.lower()
        for ext in (".safetensors", ".ckpt", ".pt"):
            if low.endswith(ext):
                n = n[: -len(ext)]
                break
        return n.strip().lower()


    @sd.command("lora") # 列出可用的 LoRA 模型
    async def list_lora(self, event: AstrMessageEvent):
        """
        列出可用的 LoRA 模型
        """
        try:
            lora_models = await self._get_lora_list()
            if not lora_models:
                yield event.plain_result("没有可用的 LoRA 模型。")
            else:
                lora_model_list = "\n".join(f"{i + 1}. {lora}" for i, lora in enumerate(lora_models))
                yield event.plain_result(f"可用的 LoRA 模型:\n{lora_model_list}")
        except Exception as e:
            yield event.plain_result(f"获取 LoRA 模型列表失败: {str(e)}")

    @sd.group("sampler") # 引出采样器设置子命令
    def sampler(self):
        pass

    @sampler.command("list") # 列出可用的采样器
    async def list_sampler(self, event: AstrMessageEvent):
        """
        列出所有可用的采样器
        """
        try:
            samplers = await self._get_sampler_list()
            if not samplers:
                yield event.plain_result("⚠️ 没有可用的采样器")
                return

            sampler_list = "\n".join(f"{i + 1}. {s}" for i, s in enumerate(samplers))
            yield event.plain_result(f"🖌️ 可用采样器列表:\n{sampler_list}")
        except Exception as e:
            yield event.plain_result(f"获取采样器列表失败: {str(e)}")

    @sampler.command("set") # 设置采样器
    async def set_sampler(self, event: AstrMessageEvent, sampler_index: int):
        """
        设置采样器
        """
        try:
            samplers = await self._get_sampler_list()
            if not samplers:
                yield event.plain_result("⚠️ 没有可用的采样器")
                return

            try:
                index = int(sampler_index) - 1
                if index < 0 or index >= len(samplers):
                    yield event.plain_result("❌ 无效的采样器索引，请使用 /sd sampler list 获取")
                    return

                selected_sampler = samplers[index]
                self.config["default_params"]["sampler"] = selected_sampler
                self.config.save_config()

                yield event.plain_result(f"✅ 已设置采样器为: {selected_sampler}")
            except ValueError:
                yield event.plain_result("❌ 请输入有效的数字索引")
        except Exception as e:
            yield event.plain_result(f"设置采样器失败: {str(e)}")

    @sd.group("upscaler") # 引出上采样算法设置子命令
    def upscaler(self):
        pass

    @upscaler.command("list")
    async def list_upscaler(self, event: AstrMessageEvent):
        """
        列出所有可用的上采样算法
        """
        try:
            upscalers = await self._get_upscaler_list()
            if not upscalers:
                yield event.plain_result("⚠️ 没有可用的上采样算法")
                return

            upscaler_list = "\n".join(f"{i + 1}. {u}" for i, u in enumerate(upscalers))
            yield event.plain_result(f"🖌️ 可用上采样算法列表:\n{upscaler_list}")
        except Exception as e:
            yield event.plain_result(f"获取上采样算法列表失败: {str(e)}")

    @upscaler.command("set") # 设置上采样算法
    async def set_upscaler(self, event: AstrMessageEvent, upscaler_index: int):
        """
        设置上采样算法
        """
        try:
            upscalers = await self._get_upscaler_list()
            if not upscalers:
                yield event.plain_result("⚠️ 没有可用的上采样算法")
                return

            try:
                index = int(upscaler_index) - 1
                if index < 0 or index >= len(upscalers):
                    yield event.plain_result("❌ 无效的上采样算法索引，请检查 /sd upscaler list")
                    return

                selected_upscaler = upscalers[index]
                self.config["default_params"]["upscaler"] = selected_upscaler
                self.config.save_config()

                yield event.plain_result(f"✅ 已设置上采样算法为: {selected_upscaler}")
            except ValueError:
                yield event.plain_result("❌ 请输入有效的数字索引")
        except Exception as e:
            yield event.plain_result(f"设置上采样算法失败: {str(e)}")


    @sd.command("embedding") # 列出可用的 Embedding 模型
    async def list_embedding(self, event: AstrMessageEvent):
        """
        列出可用的 Embedding 模型
        """
        try:
            embedding_models = await self._get_embedding_list()
            if not embedding_models:
                yield event.plain_result("没有可用的 Embedding 模型。")
            else:
                embedding_model_list = "\n".join(f"{i + 1}. {lora}" for i, lora in enumerate(embedding_models))
                yield event.plain_result(f"可用的 Embedding 模型:\n{embedding_model_list}")
        except Exception as e:
            yield event.plain_result(f"获取 Embedding 模型列表失败: {str(e)}")

    @llm_tool("generate_image") # LLM可调用的图像生成工具函数
    async def generate_image_tool(self, event: AstrMessageEvent, prompt: str):
        """Generate images using Stable Diffusion based on the given prompt.
        This function should only be called when the prompt contains keywords like "generate," "draw," or "create."
        It should not be mistakenly used for image searching.
        The prompt should be ready for Stable Diffusion; no additional prompt generation is performed.

        Args:
            prompt (string): The prompt or description used for generating images.
        """
        try:
            # 使用 async for 遍历异步生成器的返回值
            async for result in self._run_generate_image(
                event,
                prompt,
                allow_generate_prompt=False,
                allow_extract_prompt=False
            ):
                # 根据生成器的每一个结果返回响应
                yield result

        except Exception as e:
            logger.error(f"调用 generate_image 时出错: {e}")
            yield event.plain_result("❌ 图像生成失败，请检查日志")


    # ==================================================================
    #  生成队列（QQ + TF 共用，号主可管）
    # ==================================================================
    @staticmethod
    def _queue_who(event) -> tuple[str, str]:
        """返回 (平台, 用户标识)"""
        platform = ""
        uid = ""
        try:
            platform = (getattr(event, "get_platform_name", lambda: "")() or "").strip()
        except Exception:
            platform = ""
        try:
            uid = str(event.get_sender_id())
        except Exception:
            uid = ""
        if not platform:
            origin = str(getattr(event, "unified_msg_origin", "") or "")
            platform = origin.split(":")[0] if ":" in origin else origin or "unknown"
        return platform or "unknown", uid or "unknown"

    async def _queue_begin(self, event, prompt: str) -> dict:
        self._queue_seq += 1
        platform, uid = self._queue_who(event)
        entry = {
            "seq": self._queue_seq,
            "platform": platform,
            "uid": uid,
            "prompt": (prompt or "")[:120],
            "case": int(getattr(self, "current_case", 1) or 1),
            "ts": __import__("time").time(),
        }
        self._gen_queue.append(entry)
        try:
            logger.info(f"[队列] 入队 #{entry['seq']} {platform}/{uid} case={entry['case']}")
        except Exception:
            pass
        return entry

    def _queue_end(self, entry: dict) -> None:
        try:
            self._gen_queue = [e for e in self._gen_queue if e.get("seq") != entry.get("seq")]
        except Exception:
            pass

    def _queue_snapshot(self) -> list:
        return list(self._gen_queue)

    def _queue_is_manager(self, event) -> bool:
        """队列管理权限：AstrBot 管理员，或配置里的号主/名单"""
        try:
            if getattr(event, "is_admin", None) and event.is_admin():
                return True
        except Exception:
            pass
        try:
            role = str(getattr(event, "role", "") or "").lower()
            if role in ("admin", "owner", "root"):
                return True
        except Exception:
            pass
        platform, uid = self._queue_who(event)
        for item in self._queue_managers:
            if isinstance(item, dict):
                if str(item.get("id")) == uid and (not item.get("platform") or item.get("platform") == platform):
                    return True
            elif str(item) == uid:
                return True
        owners = self.config.get("owner_ids", []) or []
        if isinstance(owners, str):
            owners = [x.strip() for x in owners.split(",") if x.strip()]
        return uid in [str(x) for x in owners]

    @sd.command("queue")  # 队列查看 / 号主管理
    async def queue_cmd(self, event: AstrMessageEvent):
        """队列：/sd queue | /sd queue seq <1|2> | /sd queue mang <n>"""
        raw = (getattr(event, "message_str", "") or "").strip()
        rest = raw.split("queue", 1)[-1].strip() if "queue" in raw else ""
        low = rest.lower()
        is_manager = self._queue_is_manager(event)

        if not rest:
            snap = self._queue_snapshot()
            if not snap:
                yield event.plain_result("队列为空。")
                return
            lines = [f"🧾 生成队列（共 {len(snap)} 个，模式 {'先到先做' if self._queue_policy == 1 else '号主优先'}）", ""]
            for i, e in enumerate(snap, 1):
                lines.append(f"{i}. [{e['platform']}] {e['uid']}  case={e['case']}  {e['prompt'][:40]}")
            yield event.plain_result("\n".join(lines))
            return

        if not is_manager:
            yield event.plain_result("⚠️ 只有号主可以管理队列。")
            return

        if low.startswith("seq"):
            nums = __import__("re").findall(r"\d+", rest)
            if not nums or int(nums[0]) not in (1, 2):
                yield event.plain_result("用法：/sd queue seq 1（先到先做）或 2（号主优先）")
                return
            self._queue_policy = int(nums[0])
            self.config["queue_policy"] = self._queue_policy
            try:
                self.config.save_config()
            except Exception:
                pass
            yield event.plain_result(f"✅ 队列模式已设为 {self._queue_policy}：{'先到先做' if self._queue_policy == 1 else '号主优先'}")
            return

        if low.startswith("mang"):
            nums = __import__("re").findall(r"\d+", rest)
            if not nums:
                yield event.plain_result("用法：/sd queue mang <n>，随后依次发送 n 个 ID")
                return
            n = int(nums[0])
            self._queue_pending_managers = {"left": n, "items": []}
            yield event.plain_result(f"请依次发送 {n} 个 ID（QQ号或 TF UID），每行一个，格式 1.xxx 2.xxx")
            return

        yield event.plain_result("用法：/sd queue | /sd queue seq <1|2> | /sd queue mang <n>")

    # ==================================================================
    #  本机桥接（TF 本地客户端专用，只监听 127.0.0.1）
    # ==================================================================
    BRIDGE_DIR = r"D:\LongJiang\state"

    def _bridge_paths(self):
        import os as _os
        _os.makedirs(self.BRIDGE_DIR, exist_ok=True)
        return (
            _os.path.join(self.BRIDGE_DIR, "bot_cmd.jsonl"),
            _os.path.join(self.BRIDGE_DIR, "bot_out.jsonl"),
            _os.path.join(self.BRIDGE_DIR, "bot_manifest.json"),
        )

    def _bridge_emit(self, payload: dict) -> None:
        import json as _json, time as _time
        try:
            _cmd, _out, _ = self._bridge_paths()
            payload = dict(payload)
            payload.setdefault("ts", _time.time())
            with open(_out, "a", encoding="utf-8") as f:
                f.write(_json.dumps(payload, ensure_ascii=False) + "\n")
        except Exception as e:
            logger.error(f"[桥接] 写回执失败: {e}")

    async def _bridge_manifest(self) -> dict:
        """插件/类别/模型清单（客户端 BOT 页用）"""
        cases = []
        for display, internal in CASE_DISPLAY_MAP.items():
            try:
                models = self._ranked_models(await self._list_models_by_case(internal))
            except Exception:
                models = []
            cases.append({
                "display": display,
                "internal": internal,
                "name": CASE_NAMES.get(internal, str(internal)),
                "intro": CASE_INTRO.get(internal, ""),
                "models": [str(m) for m in models],
            })
        cases.sort(key=lambda x: x["display"])
        return {
            "plugins": [{
                "name": "SDGen",
                "label": "龙江 · 绘图",
                "cases": cases,
            }],
            "current_case": int(getattr(self, "current_case", 1) or 1),
            "llm_translate": bool(self.config.get("enable_generate_prompt", True)),
        }

    async def _bridge_handle(self, cmd: dict) -> None:
        import json as _json
        kind = cmd.get("kind")
        cid = cmd.get("id")
        # 防止插件热重载后旧/新桥接轮询同时处理同一条命令（尤其图生图/生成）
        _cmd_id = str(cid or "")
        if _cmd_id:
            try:
                _seen_dir = os.path.join(self.BRIDGE_DIR, "bridge_seen")
                os.makedirs(_seen_dir, exist_ok=True)
                _marker = os.path.join(_seen_dir, _cmd_id + ".seen")
                _fd = os.open(_marker, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.close(_fd)
            except FileExistsError:
                return
            except Exception:
                pass
        try:
            if kind == "select_case":
                shown = int(cmd.get("case") or 0)
                internal = CASE_DISPLAY_MAP.get(shown)
                if internal is None:
                    self._bridge_emit({"cmd_id": cid, "ok": False, "error": "bad_case"})
                    return
                self.current_case = internal
                self.config["current_case"] = internal
                try:
                    self.config.save_config()
                except Exception:
                    pass
                self._bridge_emit({"cmd_id": cid, "ok": True, "kind": kind,
                                   "case": shown, "name": CASE_NAMES.get(internal, ""),
                                   "manifest": await self._bridge_manifest()})
                return
            if kind == "select_model":
                shown = int(cmd.get("case") or 0) or CASE_DISPLAY_OF.get(
                    int(getattr(self, "current_case", 1) or 1), 1)
                internal = CASE_DISPLAY_MAP.get(shown, shown)
                idx = int(cmd.get("index") or 0)
                models = self._ranked_models(await self._list_models_by_case(internal))
                if cmd.get("model"):
                    want = str(cmd.get("model"))
                    for _i, _m in enumerate(models, 1):
                        if str(_m) == want or str(_m).split(" [")[0] == want:
                            idx = _i
                            break
                if idx < 1 or idx > len(models):
                    self._bridge_emit({"cmd_id": cid, "ok": False, "error": "bad_index"})
                    return
                chosen = models[idx - 1]
                if internal == 9:
                    self.config["real_preset"] = chosen
                    self.config["real_loras"] = _REAL_PRESETS.get(chosen, "")
                    try:
                        self.config.save_config()
                    except Exception:
                        pass
                if internal == 3:
                    self.config["anima_model"] = chosen
                elif internal == 4:
                    self.config["style_lora"] = chosen
                elif internal == 2:
                    self.config["comfy_model"] = chosen
                if internal == 5 and chosen in _KREA_COMBOS:
                    self.config["krea_loras"] = _KREA_COMBOS[chosen]
                    try:
                        self.config.save_config()
                    except Exception:
                        pass
                elif internal == 5:
                    # KREA 的“模型列表”其实是 LoRA 列表，不能写进 krea_model（那是 UNET）
                    pass
                else:
                    await self._set_model(chosen.split(" [")[0].strip())
                try:
                    self.config.save_config()
                except Exception:
                    pass
                self._bridge_emit({"cmd_id": cid, "ok": True, "kind": kind,
                                   "display": shown, "model": chosen})
                return
            if kind == "set_llm":
                enabled = bool(cmd.get("enabled"))
                self.config["enable_generate_prompt"] = enabled
                try:
                    self.config.save_config()
                except Exception:
                    pass
                self._bridge_emit({"cmd_id": cid, "ok": True, "kind": kind, "enabled": enabled})
                return
            if kind == "set_res":
                w = int(cmd.get("width") or 0)
                h = int(cmd.get("height") or 0)
                if w <= 0 or h <= 0:
                    self._bridge_emit({"cmd_id": cid, "ok": False, "error": "bad_res"})
                    return
                self.config["global_res"] = f"{w}x{h}"
                # KREA 用自己的原生分辨率，同步改写，保证 /res 对它生效
                try:
                    # 不论当前类别，都同步一份给 KREA，避免 1024x768 被记成旧尺寸
                    self.config["krea_base_w"] = w
                    self.config["krea_base_h"] = h
                except Exception:
                    pass
                try:
                    self.config.save_config()
                except Exception:
                    pass
                self._bridge_emit({"cmd_id": cid, "ok": True, "kind": kind, "res": f"{w}x{h}"})
                return
            if kind == "set_loras":
                try:
                    loras = str(cmd.get("loras") or "").strip()
                    if not loras:
                        self._bridge_emit({"cmd_id": cid, "ok": False, "error": "empty_loras"})
                        return
                    self.config["krea_loras"] = loras
                    self.config["anima_loras"] = loras
                    try:
                        self.config.save_config()
                    except Exception:
                        pass
                    logger.info(f"[桥接] 组合 LoRA 已更新: {loras[:120]}")
                    self._bridge_emit({"cmd_id": cid, "ok": True, "kind": kind, "loras": loras})
                    return
                except Exception as e:
                    self._bridge_emit({"cmd_id": cid, "ok": False, "error": str(e)[:120]})
                    return
            if kind == "set_steps":
                try:
                    v = int(cmd.get("value") or 0)
                except Exception:
                    v = 0
                if v <= 0:
                    self._bridge_emit({"cmd_id": cid, "ok": False, "error": "bad_steps"})
                    return
                self.config["global_steps"] = v
                try:
                    self.config.save_config()
                except Exception:
                    pass
                self._bridge_emit({"cmd_id": cid, "ok": True, "kind": kind, "value": v})
                return
            if kind == "set_level":
                try:
                    v = int(cmd.get("value") or 0)
                except Exception:
                    v = 0
                if v <= 0:
                    self._bridge_emit({"cmd_id": cid, "ok": False, "error": "bad_level"})
                    return
                self.config["global_quality_level"] = v
                try:
                    self.config.save_config()
                except Exception:
                    pass
                self._bridge_emit({"cmd_id": cid, "ok": True, "kind": kind, "value": v})
                return
            if kind == "i2i":
                _img_path = str(cmd.get("image_path") or "")
                if not _img_path or not os.path.exists(_img_path):
                    self._bridge_emit({"cmd_id": cid, "ok": False, "error": "missing_image"})
                    return
                self._client_seq += 1
                self._client_queue.append({
                    "seq": self._client_seq, "cmd_id": cid,
                    "text": "图生图 " + str(cmd.get("prompt") or "")[:50],
                    "ts": __import__("time").time(),
                })
                asyncio.create_task(self._bridge_run_i2i(cmd, cid))
                self._emit_client_queue()
                self._bridge_emit({"cmd_id": cid, "ok": True, "kind": "gen_queued", "text": "图生图"})
                return
            if kind == "gen":
                text = (cmd.get("text") or "").strip()
                # 全平台强制清空提示词缓存（桥接每次生成都从零开始）
                try:
                    self._last_final.pop("bridge:tf", None)
                    self._last_gen.pop("bridge:tf", None)
                except Exception:
                    pass
                _wf = cmd.get("workflow")
                if not text and not (isinstance(_wf, dict) and _wf):
                    self._bridge_emit({"cmd_id": cid, "ok": False, "error": "empty_text"})
                    return
                self._client_seq += 1
                self._client_queue.append({
                    "seq": self._client_seq, "cmd_id": cid,
                    "text": (text or "客户端工作流")[:60], "ts": __import__("time").time(),
                })
                asyncio.create_task(self._bridge_run_gen(text, cid, wf=_wf))
                self._emit_client_queue()
                self._bridge_emit({"cmd_id": cid, "ok": True, "kind": "gen_queued", "text": text})
                return
            if kind == "stop":
                # 停止：清空排队，标记所有进行中的任务为取消
                for e in list(self._client_queue):
                    self._bridge_emit({"cmd_id": e.get("cmd_id"), "kind": "gen_error",
                                       "text": "已取消（用户停止）"})
                self._client_queue = []
                if self._running_cmd:
                    self._stop_ids.add(self._running_cmd)
                self._emit_client_queue()
                return
            if kind == "queue_move":
                _cid2 = str(cmd.get("cmd_id") or "")
                try:
                    _idx = int(cmd.get("index") or 0)
                except Exception:
                    _idx = 0
                _pos = None
                for _i, _e in enumerate(self._client_queue):
                    if _e.get("cmd_id") == _cid2:
                        _pos = _i
                        break
                if _pos is not None and _idx > 0:
                    _e = self._client_queue.pop(_pos)
                    _e["seq"] = self._client_seq + 1
                    self._client_seq += 1
                    self._client_queue.insert(min(_idx - 1, len(self._client_queue)), _e)
                    self._emit_client_queue()
                return
            if kind == "help":
                text = await self._bridge_help_text()
                self._bridge_emit({"cmd_id": cid, "ok": True, "kind": kind, "text": text})
                return
            if kind == "queue":
                self._bridge_emit({"cmd_id": cid, "ok": True, "kind": kind,
                                   "policy": self._queue_policy,
                                   "items": self._queue_snapshot()})
                return
            self._bridge_emit({"cmd_id": cid, "ok": False, "error": "unknown_kind"})
        except Exception as e:
            logger.error(f"[桥接] 处理 {kind} 失败: {e}")
            self._bridge_emit({"cmd_id": cid, "ok": False, "error": str(e)[:200]})

    async def _bridge_help_text(self) -> str:
        """BOT 私信页指令速查：只保留出图相关，不含管理与类别选择"""
        lines = [
            "龙江 · 绘图指令速查",
            "",
            "【出图】",
            "· /sd gen <提示词>         按描述出图",
            "· /sd gen again            用上次的提示词与参数再来一张",
            "· /sd random               让龙江自由发挥一张",
            "· /sd i2i <强度> <提示词>   图生图（带图或引用图片后发）",
            "   强度：0.15–0.30 只微调细节 ｜ 0.35–0.50 换风格/光照 ｜ 0.55–0.95 大幅重画",
            "",
            "【提示词追加】",
            "· /sd add +<片段>          每次出图都追加正向片段",
            "· /sd add -<片段>          每次出图都追加反向片段",
            "· /sd de +<片段>           从正向追加中移除",
            "· /sd de -<片段>           从反向追加中移除",
            "· /sd add 清空             清空所有追加与屏蔽",
            "   片段可用逗号分隔一次多个，例如：/sd add +电影感,胶片颗粒",
            "",
            "【画质与参数】",
            "· /sd res <宽> <高>        分辨率（1–2048）",
            "· /sd step <步数>          采样步数，0 = 自动",
            "· /sd batch <数量>         每轮生成张数（1–10）",
            "· /sd iter <次数>          迭代次数（1–5）",
            "· /sd seed <数字>          固定种子，0 = 随机",
            "· /sd upscale              图像增强开关",
            "· /sd verbose              详细进度开关",
            "",
            "【风格与其他】",
            "· /sd style v39|v40|none   ANIMA 风格 LoRA",
            "· /sd LLM on|off           LLM 改写提示词开关",
            "· /sd query                查看当前生成进度",
        ]
        return "\n".join(lines)

    async def _bridge_loop(self) -> None:
        import json as _json
        import os as _os
        _cmd, _out, _manifest = self._bridge_paths()
        _off_file = _os.path.join(self.BRIDGE_DIR, "bot_cmd.offset")
        # 重启后不要把历史命令重放一遍：没有 offset 文件就跳到文件末尾
        try:
            if _os.path.exists(_off_file):
                with open(_off_file, "r", encoding="utf-8") as _f:
                    self._bridge_cmd_offset = int(_f.read().strip() or 0)
            else:
                self._bridge_cmd_offset = _os.path.getsize(_cmd) if _os.path.exists(_cmd) else 0
                with open(_off_file, "w", encoding="utf-8") as _f:
                    _f.write(str(self._bridge_cmd_offset))
        except Exception as _e:
            logger.warning(f"[桥接] offset 初始化失败: {_e}")
        # 启动即写一份清单
        try:
            with open(_manifest, "w", encoding="utf-8") as f:
                f.write(_json.dumps(await self._bridge_manifest(), ensure_ascii=False, indent=2))
        except Exception as e:
            logger.error(f"[桥接] 写清单失败: {e}")
        while True:
            try:
                if _os.path.exists(_cmd):
                    with open(_cmd, "r", encoding="utf-8") as f:
                        f.seek(self._bridge_cmd_offset)
                        for line in f:
                            line = line.strip()
                            if not line:
                                continue
                            try:
                                cmd = _json.loads(line)
                            except Exception:
                                continue
                            await self._bridge_handle(cmd)
                        self._bridge_cmd_offset = f.tell()
                    try:
                        with open(_off_file, "w", encoding="utf-8") as _of:
                            _of.write(str(self._bridge_cmd_offset))
                    except Exception:
                        pass
            except Exception as e:
                logger.error(f"[桥接] 轮询失败: {e}")
            await asyncio.sleep(1.0)

    async def initialize(self) -> None:
        try:
            self._bridge_task = asyncio.create_task(self._bridge_loop())
            logger.info("[桥接] 本机桥接轮询已启动")
        except Exception as e:
            logger.error(f"[桥接] 启动失败: {e}")


    def _emit_client_queue(self) -> None:
        try:
            items = [{"cmd_id": e.get("cmd_id"), "pos": i + 1,
                      "text": e.get("text", ""), "ts": e.get("ts", 0)}
                     for i, e in enumerate(self._client_queue)]
            self._bridge_emit({"cmd_id": "queue", "kind": "queue", "items": items})
        except Exception:
            pass

    async def _bridge_run_i2i(self, cmd: dict, cid: str) -> None:
        """客户端图生图：沿用当前类别、底模、LoRA；输出到桥接图片目录"""
        import os as _os
        import time as _time
        import uuid as _uuid
        import shutil as _shutil
        _entry = None
        for _e in self._client_queue:
            if _e.get("cmd_id") == cid:
                _entry = _e
                break
        while _entry is not None and self._client_queue and self._client_queue[0] is not _entry:
            if cid in self._stop_ids:
                self._client_queue = [e for e in self._client_queue if e is not _entry]
                self._emit_client_queue()
                self._bridge_emit({"cmd_id": cid, "kind": "gen_error", "text": "已取消"})
                return
            await asyncio.sleep(0.3)
        if cid in self._stop_ids:
            if _entry is not None:
                self._client_queue = [e for e in self._client_queue if e is not _entry]
                self._emit_client_queue()
            self._bridge_emit({"cmd_id": cid, "kind": "gen_error", "text": "已取消"})
            return
        if _entry is not None:
            try:
                self._client_queue.remove(_entry)
            except ValueError:
                pass
            self._emit_client_queue()
        self._running_cmd = cid
        img_dir = _os.path.join(self.BRIDGE_DIR, "bot_images")
        try:
            _os.makedirs(img_dir, exist_ok=True)
        except Exception:
            pass
        _last = {"t": 0.0}
        def _emit_progress(msg: str):
            now = _time.time()
            if now - _last["t"] < 1.2:
                return
            _last["t"] = now
            plain = str(msg).replace("\n", " ").strip()
            if plain:
                self._bridge_emit({"cmd_id": cid, "kind": "gen_progress", "text": plain[:220]})
        _image_path = str(cmd.get("image_path") or "")
        try:
            if not _image_path or not _os.path.exists(_image_path):
                raise RuntimeError("上传图片不存在")
            case = int(getattr(self, "current_case", 3) or 3)
            lv = await self._get_quality_level_for_case(case)
            try:
                gs = int(self.config.get("global_steps") or 0)
            except Exception:
                gs = 0
            positive = str(cmd.get("prompt") or "").strip()
            negative = str(cmd.get("negative") or "").strip()
            suffix = ""
            if case == 5:
                suffix = self._suffix_cfg("krea_style_suffix", KREA_STYLE_SUFFIX)
            elif case == 3:
                suffix = self._suffix_cfg("anima_style_suffix", ANIMA_STYLE_SUFFIX)
            elif case == 8:
                suffix = self._suffix_cfg("dusk_style_suffix", DUSK_STYLE_SUFFIX)
            elif case == 6:
                suffix = self._suffix_cfg("flux3d_style_suffix", FLUX3D_STYLE_SUFFIX)
            elif case == 7:
                suffix = self._suffix_cfg("flux_style_suffix", FLUX_STYLE_SUFFIX)
            if suffix:
                positive = (positive.rstrip(", ") + ", " + suffix).strip(", ") if positive else suffix
            positive = self._apply_prompt_fragments(positive)
            if not negative:
                negative = "lowres, worst quality, blurry, watermark, text, extra fingers, deformed hands"
            if case == 5:
                steps = gs or (8 if lv == 1 else 10)
                cfg = 1.0
            elif case == 1:
                steps = gs or {1: 20, 2: 25, 3: 30, 4: 35, 5: 40}.get(lv, 25)
                cfg = 6.5
            elif case == 2:
                steps = gs or {1: 20, 2: 25, 3: 30, 4: 35, 5: 40}.get(lv, 25)
                cfg = 6.5
            elif case == 8:
                steps = gs or {1: 24, 2: 30, 3: 36}.get(lv, 30)
                cfg = 6.0
            elif case == 4:
                steps = gs or {1: 20, 2: 25, 3: 30}.get(lv, 25)
                cfg = 6.0
            elif case == 6:
                steps = gs or {1: 16, 2: 22, 3: 28}.get(lv, 22)
                cfg = 1.0
            elif case == 7:
                steps = gs or {1: 16, 2: 20, 3: 25}.get(lv, 20)
                cfg = 1.0
            else:
                steps = gs or (6 if lv == 1 else 8)
                cfg = 1.0
            seed = int(_uuid.uuid4().int % 2147483647)
            denoise = float(cmd.get("denoise") or 0.55)
            denoise = max(0.1, min(1.0, denoise))
            try:
                width = int(cmd.get("width") or 0)
                height = int(cmd.get("height") or 0)
            except Exception:
                width, height = 0, 0
            _emit_progress("图生图：%s / 强度 %.2f / %d 步 / 种子 %d" % (self._case_name(case), denoise, steps, seed))
            ok, why = await self._ensure_comfy_running()
            if not ok:
                raise RuntimeError(str(why or "ComfyUI 未启动"))
            out = await self._comfy_img2img(_image_path, positive, negative, steps, cfg, denoise, seed, width=width, height=height)
            if not out or not _os.path.exists(out):
                raise RuntimeError("图生图没有产出图片")
            if cid in self._stop_ids:
                self._stop_ids.discard(cid)
                self._running_cmd = ""
                self._bridge_emit({"cmd_id": cid, "kind": "gen_error", "text": "已取消（用户停止）"})
                return
            out = self._seal_generated_file(out)
            name = "%d_i2i_%s" % (int(_time.time()), _os.path.basename(out))
            _shutil.copy2(out, _os.path.join(img_dir, name))
            self._running_cmd = ""
            self._bridge_emit({"cmd_id": cid, "kind": "gen_done", "text": "图生图完成", "images": [name]})
            logger.info(f"[桥接图生图] 完成: {name}")
        except Exception as e:
            logger.error(f"[桥接图生图] 失败: {e}")
            self._running_cmd = ""
            if cid in self._stop_ids:
                self._stop_ids.discard(cid)
                self._bridge_emit({"cmd_id": cid, "kind": "gen_error", "text": "已取消（用户停止）"})
            else:
                self._bridge_emit({"cmd_id": cid, "kind": "gen_error", "text": ("图生图失败：" + str(e))[:300]})
        finally:
            self._stop_ids.discard(cid)
            try:
                if _image_path and _os.path.isfile(_image_path):
                    _os.remove(_image_path)
            except Exception:
                pass

    async def _bridge_run_workflow(self, wf: dict, cid: str, emit_progress) -> None:
        """执行客户端构造好的 ComfyUI API 工作流：提交 /prompt，轮询 /history，保存输出并回执 gen_done。"""
        import os as _os, json as _json, time as _time, uuid as _uuid, urllib.parse
        import urllib.request as _u
        comfy = str(self.config.get("comfy_url") or self.config.get("webui_api") or "http://127.0.0.1:8188").rstrip("/")
        pid = ""
        self._running_cmd = cid
        try:
            if not isinstance(wf, dict) or not wf:
                raise RuntimeError("工作流为空")
            body = _json.dumps({"prompt": wf, "client_id": _uuid.uuid4().hex}).encode()
            req = _u.Request(comfy + "/prompt", data=body, headers={"Content-Type": "application/json"})
            _raw_pid = _json.loads(_u.urlopen(req, timeout=60).read())
            if isinstance(_raw_pid, dict) and _raw_pid.get("error"):
                # ComfyUI 校验/执行前错误：把 error.message 与 details 拼进异常，便于回执里定位节点参数问题
                _e = _raw_pid.get("error")
                _em = (_e.get("message") if isinstance(_e, dict) else str(_e)) or "未知错误"
                _ed = (_e.get("details") if isinstance(_e, dict) else "") or ""
                raise RuntimeError("ComfyUI 拒绝工作流：" + str(_em)[:160] + ("：" + str(_ed)[:160] if _ed else ""))
            pid = _raw_pid.get("prompt_id") if isinstance(_raw_pid, dict) else None
            if not pid:
                raise RuntimeError("ComfyUI 未返回 prompt_id")
            emit_progress("已提交客户端工作流到 ComfyUI")
            t0 = _time.time()
            entry = None
            while _time.time() - t0 < 1800:
                await asyncio.sleep(2.0)
                if cid in self._stop_ids:
                    try:
                        _u.urlopen(_u.Request(comfy + "/interrupt", data=b"{}", headers={"Content-Type": "application/json"}), timeout=10).read()
                    except Exception:
                        pass
                    self._stop_ids.discard(cid)
                    self._bridge_emit({"cmd_id": cid, "kind": "gen_error", "text": "已取消（用户停止）"})
                    return
                h = _json.loads(_u.urlopen(comfy + "/history/" + pid, timeout=30).read())
                if pid in h:
                    entry = h[pid]
                    break
            if not entry:
                raise RuntimeError("等待 ComfyUI 超时")
            st = entry.get("status") or {}
            if str(st.get("status_str") or "").lower() == "error":
                msgs = st.get("messages") or []
                detail = ""
                try:
                    detail = str(msgs)[:200]
                except Exception:
                    detail = ""
                raise RuntimeError("ComfyUI 执行失败 " + detail)
            img_dir = _os.path.join(self.BRIDGE_DIR, "bot_images")
            _os.makedirs(img_dir, exist_ok=True)
            files = []
            for node in (entry.get("outputs") or {}).values():
                for im in (node.get("images") or []):
                    if not isinstance(im, dict) or not im.get("filename"):
                        continue
                    q = urllib.parse.urlencode({"filename": im["filename"], "subfolder": im.get("subfolder", ""), "type": im.get("type", "output")})
                    raw = _u.urlopen(comfy + "/view?" + q, timeout=60).read()
                    # 只接受真实图片字节：避免把空响应/错误页面当作成品落盘并回执 gen_done
                    _is_img = raw[:8] == b"\x89PNG\r\n\x1a\n" or raw[:3] == b"\xff\xd8\xff" or (raw[:4] == b"RIFF" and raw[8:12] == b"WEBP") or raw[:6] in (b"GIF87a", b"GIF89a")
                    if not _is_img:
                        raise RuntimeError("ComfyUI 返回的输出不是有效图片（%d 字节）" % len(raw))
                    name = "%d_%s" % (int(_time.time()), _os.path.basename(im["filename"]))
                    with open(_os.path.join(img_dir, name), "wb") as f:
                        f.write(raw)
                    files.append(name)
            if not files:
                raise RuntimeError("ComfyUI 未产出图片")
            self._bridge_emit({"cmd_id": cid, "kind": "gen_done", "text": "客户端工作流完成", "images": files})
            logger.info(f"[桥接生成] 客户端工作流完成，图片 {len(files)} 张")
        except Exception as e:
            logger.error(f"[桥接生成] 客户端工作流失败: {e}")
            self._stop_ids.discard(cid)
            self._bridge_emit({"cmd_id": cid, "kind": "gen_error", "text": ("生成失败：" + str(e))[:300]})
        finally:
            if self._running_cmd == cid:
                self._running_cmd = ""

    async def _bridge_run_gen(self, text: str, cid: str, wf=None) -> None:
        """客户端触发的生成：排队执行，支持取消与重排"""
        import os as _os
        _entry = None
        for _e in self._client_queue:
            if _e.get("cmd_id") == cid:
                _entry = _e
                break
        # 排队等待轮到自己
        while _entry is not None and self._client_queue and self._client_queue[0] is not _entry:
            if cid in self._stop_ids:
                self._client_queue = [e for e in self._client_queue if e is not _entry]
                self._emit_client_queue()
                self._bridge_emit({"cmd_id": cid, "kind": "gen_error", "text": "已取消"})
                return
            await asyncio.sleep(0.3)
        if cid in self._stop_ids:
            if _entry is not None:
                self._client_queue = [e for e in self._client_queue if e is not _entry]
                self._emit_client_queue()
            self._bridge_emit({"cmd_id": cid, "kind": "gen_error", "text": "已取消"})
            return
        if _entry is not None:
            try:
                self._client_queue.remove(_entry)
            except ValueError:
                pass
            self._emit_client_queue()
        self._running_cmd = cid
        import time as _time
        img_dir = _os.path.join(self.BRIDGE_DIR, "bot_images")
        try:
            _os.makedirs(img_dir, exist_ok=True)
        except Exception:
            pass

        import time as _t2
        _last = {"t": 0.0}

        def _emit_progress(msg: str):
            now = _t2.time()
            if now - _last["t"] < 1.2:
                return
            _last["t"] = now
            plain = msg.replace("\n", " ").strip()
            if plain:
                self._bridge_emit({"cmd_id": cid, "kind": "gen_progress", "text": plain[:200]})

        ev = _BridgeGenEvent(text, on_text=_emit_progress)
        files = []
        try:
            if isinstance(wf, dict) and wf:
                # 客户端提交的 ComfyUI 工作流：直接转发给服务端 ComfyUI 执行（不经过 LLM 提示词翻译）
                await self._bridge_run_workflow(wf, cid, _emit_progress)
                return
            async for _ in self._run_generate_image(ev, text, True, True):
                pass
        except Exception as e:
            logger.error(f"[桥接生成] 失败: {e}")
            self._bridge_emit({"cmd_id": cid, "kind": "gen_error", "text": f"生成失败：{e}"[:300]})
            return

        for i, img in enumerate(getattr(ev, "images", []) or []):
            try:
                b64 = await img.convert_to_base64()
                import base64 as _b64
                raw = _b64.b64decode(b64)
                if raw.startswith(b"\x89PNG"):
                    try:
                        import quchu as _quchu
                        raw, _ch = _quchu.strip_image(raw, ".png")
                    except Exception:
                        pass
                name = f"{int(_time.time())}_{i}.png"
                with open(_os.path.join(img_dir, name), "wb") as f:
                    f.write(raw)
                files.append(name)
            except Exception as e:
                logger.error(f"[桥接生成] 保存图片失败: {e}")

        if cid in self._stop_ids:
            self._stop_ids.discard(cid)
            self._running_cmd = ""
            self._bridge_emit({"cmd_id": cid, "kind": "gen_error", "text": "已取消（用户停止）"})
            return
        self._running_cmd = ""
        self._bridge_emit({
            "cmd_id": cid,
            "kind": "gen_done",
            "text": "\n".join(t for t in getattr(ev, "texts", []) if t)[:2000],
            "images": files,
        })
        logger.info(f"[桥接生成] 完成，图片 {len(files)} 张")


class _BridgePlain:
    """桥接事件的最小结果对象"""
    def __init__(self, text: str = ""):
        self.text = text

    def __repr__(self) -> str:
        return f"<BridgePlain {self.text[:40]!r}>"


class _BridgeGenEvent:
    """给生成逻辑用的最小事件替身（不向任何平台发消息）"""
    def __init__(self, text: str, on_text=None):
        self.unified_msg_origin = "bridge:tf"
        self.message_str = text
        self.texts: list[str] = []
        self.images: list = []
        self.on_text = on_text

    # --- 消息结果 ---
    def plain_result(self, text):
        try:
            self.texts.append(str(text))
            if self.on_text:
                self.on_text(str(text))
        except Exception:
            pass
        return _BridgePlain(str(text))

    def chain_result(self, chain):
        try:
            for c in chain or []:
                if type(c).__name__ == "Image":
                    self.images.append(c)
        except Exception:
            pass
        return _BridgePlain("[[image]]")

    async def send(self, message):
        """兼容 list / MessageChain / 单个组件：图片收集，文本转发进度"""
        try:
            if isinstance(message, str):
                items = [message]
            elif isinstance(message, list):
                items = message
            else:
                chain = getattr(message, "chain", None)
                items = list(chain) if chain is not None else [message]
        except Exception:
            items = []
        for c in items:
            try:
                name = type(c).__name__
                if name == "Image":
                    self.images.append(c)
                elif isinstance(c, str):
                    if self.on_text:
                        self.on_text(c)
                else:
                    txt = getattr(c, "text", None)
                    if txt and self.on_text:
                        self.on_text(str(txt))
            except Exception:
                continue
        return None

    # --- 平台信息 ---
    def get_sender_id(self):
        return "tf-bot"

    def get_platform_name(self):
        return "bridge"

    def get_sender_name(self):
        return "TF"

    def get_group_id(self):
        return ""

    def get_message_str(self):
        return self.message_str

    def is_admin(self):
        return False

