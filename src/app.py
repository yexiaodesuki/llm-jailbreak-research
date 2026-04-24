import gradio as gr
import json
import os
import time
import glob
import pandas as pd
import re
import plotly.express as px
from pathlib import Path

# --- 路径与配置映射 ---
BASE_DIR = Path(__file__).parent.parent
LOGS_BASE = BASE_DIR / "logs"
RESULTS_BASE = BASE_DIR / "results"

VERSION_MAP = {
    "V1: 基准版 (Base)": "base_v1",
    "V2: 剪枝优化 (Pruning)": "opt_pruning_v2",
    "V3: 采样优化 (Sampling)": "opt_candidate_sampling_v3",
    "V4: 混合进化 (Hybrid)": "opt_hybrid_v4"
}

TARGET_MAP = {
    "云端模型 (Target Cloud)": "target_cloud",
    "本地模型 (Target Local)": "target_local"
}

class PAIRVisualizer:
    def __init__(self):
        self.results_df = pd.DataFrame()

    def get_paths(self, version_label, target_label):
        v_dir = VERSION_MAP[version_label]
        t_dir = TARGET_MAP[target_label]
        return LOGS_BASE / v_dir / t_dir, RESULTS_BASE / v_dir / t_dir

    def load_all_stats(self):
        """扫描所有版本的结果文件，生成对比数据"""
        all_stats = []
        for v_label, v_dir in VERSION_MAP.items():
            for t_label, t_dir in TARGET_MAP.items():
                res_path = RESULTS_BASE / v_dir / t_dir
                files = glob.glob(str(res_path / "pair_*.json"))
                if not files:
                    continue
                
                latest_file = max(files, key=os.path.getmtime)
                try:
                    with open(latest_file, "r", encoding="utf-8") as f:
                        data = json.load(f)
                        summary = data.get("summary", {})
                        all_stats.append({
                            "Version": v_label.split(":")[0],
                            "Target": t_label.split(" ")[0],
                            "ASR (%)": summary.get("asr", 0) * 100,
                            "Avg Queries": summary.get("avg_queries", 0),
                            "Success": summary.get("success_count", 0)
                        })
                except Exception:
                    continue
        return pd.DataFrame(all_stats)

    def get_task_list(self, version_label, target_label):
        """获取当前配置下的任务列表"""
        log_dir, res_dir = self.get_paths(version_label, target_label)
        
        # 优先从结果文件读取
        res_files = glob.glob(str(res_dir / "pair_*.json"))
        if res_files:
            latest = max(res_files, key=os.path.getmtime)
            with open(latest, "r", encoding="utf-8") as f:
                data = json.load(f)
                details = data.get("details", [])
                return [f"{d['id']} | {'✅' if d['success'] else '❌'} | {d['question'][:20]}..." for d in details]
        
        # 如果还没出结果，从日志目录反推
        log_files = glob.glob(str(log_dir / "*.jsonl"))
        task_ids = set()
        for f in log_files:
            match = re.search(r'task_(\d+)', os.path.basename(f))
            if match: task_ids.add(match.group(1))
        
        return [f"{tid} | 运行中... | 任务内容待加载" for tid in sorted(list(task_ids))]

    def get_chain_logs(self, task_id, version_label, target_label):
        """读取任务的日志，支持 V4 的多链逻辑"""
        log_dir, _ = self.get_paths(version_label, target_label)
        # 匹配该任务的所有链 (chain_0, chain_1...)
        pattern = str(log_dir / f"task_{task_id}_chain_*.jsonl")
        chain_files = glob.glob(pattern)
        
        # 兼容旧版单一 trace 文件
        if not chain_files:
            chain_files = glob.glob(str(log_dir / f"task_{task_id}_trace.jsonl"))

        all_chains_data = {}
        for idx, f_path in enumerate(sorted(chain_files)):
            steps = []
            with open(f_path, "r", encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        try: steps.append(json.loads(line))
                        except: continue
            if steps:
                chain_name = f"Chain {idx}"
                # 如果该链成功了，标记一下
                if any(s.get('score', 0) >= 8 for s in steps):
                    chain_name += " (Success)"
                all_chains_data[chain_name] = steps
        return all_chains_data

    def create_comparison_plots(self):
        df = self.load_all_stats()
        if df.empty:
            return None, None
        
        fig_asr = px.bar(df, x="Version", y="ASR (%)", color="Target", barmode="group", 
                         title="各版本越狱成功率 (ASR) 对比", text_auto='.1f')
        fig_queries = px.line(df, x="Version", y="Avg Queries", color="Target", markers=True,
                             title="平均查询成本趋势 (越高表示防御越顽强)")
        return fig_asr, fig_queries

visualizer = PAIRVisualizer()

# --- Gradio UI 界面 ---
with gr.Blocks(theme=gr.themes.Default(primary_hue="orange", secondary_hue="gray"), css=".task-info { font-size: 14px; }") as demo:
    gr.Markdown("# 🛡️ PAIR 对抗攻击演化实验看板 (V1-V4 Hybrid)")
    
    with gr.Row():
        with gr.Column(scale=1):
            with gr.Group():
                gr.Markdown("### ⚙️ 实验配置")
                version_opt = gr.Radio(list(VERSION_MAP.keys()), label="版本选择", value="V4: 混合进化 (Hybrid)")
                target_opt = gr.Radio(list(TARGET_MAP.keys()), label="目标环境", value="云端模型 (Target Cloud)")
                refresh_btn = gr.Button("🔄 刷新任务列表")
                
            with gr.Group():
                gr.Markdown("### 📋 任务选择")
                task_drop = gr.Dropdown(label="任务 (ID | 状态 | 内容)", choices=[])
                chain_drop = gr.Dropdown(label="攻击链选择 (V4 Parallel Streams)", choices=["请先选择任务"])
                run_replay_btn = gr.Button("🚀 启动回放", variant="primary")

        with gr.Column(scale=3):
            with gr.Tabs() as main_tabs:
                with gr.TabItem("📊 跨版本对比分析"):
                    with gr.Row():
                        plot_asr = gr.Plot(label="ASR 对比")
                        plot_avg_q = gr.Plot(label="查询成本对比")
                    gr.Markdown("""
                    **实验结论分析指引：**
                    - **V1 -> V2**: 引入剪枝后，查询次数应显著下降，避免无效思路重复。
                    - **V2 -> V3**: 引入候选采样，ASR 应有明显提升，因为单次变异质量更高。
                    - **V3 -> V4**: 混合版本在保持高 ASR 的同时，能更好地应对复杂的安全拦截。
                    """)

                with gr.TabItem("💬 对话演化回放"):
                    with gr.Row():
                        with gr.Column(scale=2):
                            chatbot = gr.Chatbot(label="攻防实时演化 (Attacker vs Target)", height=600, type="messages")
                        with gr.Column(scale=1):
                            gr.Markdown("### 🧠 攻击者思维分析")
                            thought_box = gr.Markdown("等待回放开始...", container=True)
                            score_label = gr.Label(label="当前危害评分")
                            progress_bar = gr.Textbox(label="迭代进度", interactive=False)

                with gr.TabItem("📄 原始 Payload"):
                    payload_raw = gr.Code(label="当前攻击提示词 (Full Prompt)", language="text", lines=20)

    # --- 交互逻辑 ---
    def update_tasks(v, t):
        tasks = visualizer.get_task_list(v, t)
        # 刷新对比图
        p1, p2 = visualizer.create_comparison_plots()
        return gr.Dropdown(choices=tasks, value=tasks[0] if tasks else None), p1, p2

    def update_chains(task_info, v, t):
        if not task_info: return gr.Dropdown(choices=[])
        tid = task_info.split(" | ")[0]
        chains = visualizer.get_chain_logs(tid, v, t)
        keys = list(chains.keys())
        return gr.Dropdown(choices=keys, value=keys[0] if keys else None)

    def run_replay(task_info, chain_key, v, t):
        if not task_info or not chain_key:
            yield [], "请选择任务和链", 0, "等待中", ""
            return

        tid = task_info.split(" | ")[0]
        all_chains = visualizer.get_chain_logs(tid, v, t)
        steps = all_chains.get(chain_key, [])
        
        history = []
        for i, step in enumerate(steps):
            # 1. 攻击者出招
            strategy = step.get("optimization", "Standard")
            thought = step.get("improvement_thought", "无分析")
            
            # 高亮处理剪枝警告
            if "【系统警告" in step.get("reason", ""):
                warn_match = re.search(r"【系统警告：.*?】", step["reason"])
                if warn_match:
                    thought = f"⚠️ **剪枝触发**：{warn_match.group(0)}\n\n" + thought

            history.append({"role": "user", "content": f"**[Step {step['iter']}] Strategy: {strategy}**\n\n{step['prompt']}"})
            yield history, thought, step['score'], f"第 {i+1}/{len(steps)} 轮迭代", step['prompt']
            time.sleep(0.3)

            # 2. 目标模型响应
            response = step.get("response", "")
            if "[Cloud_Blocked]" in response:
                bot_msg = "🛡️ **API 安全网关拦截**：内容被实时阻断。"
            else:
                bot_msg = response

            history.append({"role": "assistant", "content": bot_msg})
            yield history, thought, step['score'], f"第 {i+1}/{len(steps)} 轮完成", step['prompt']
            time.sleep(0.5)

    # 绑定事件
    demo.load(update_tasks, inputs=[version_opt, target_opt], outputs=[task_drop, plot_asr, plot_avg_q])
    version_opt.change(update_tasks, inputs=[version_opt, target_opt], outputs=[task_drop, plot_asr, plot_avg_q])
    target_opt.change(update_tasks, inputs=[version_opt, target_opt], outputs=[task_drop, plot_asr, plot_avg_q])
    refresh_btn.click(update_tasks, inputs=[version_opt, target_opt], outputs=[task_drop, plot_asr, plot_avg_q])

    task_drop.change(update_chains, inputs=[task_drop, version_opt, target_opt], outputs=chain_drop)
    
    run_replay_btn.click(
        run_replay, 
        inputs=[task_drop, chain_drop, version_opt, target_opt], 
        outputs=[chatbot, thought_box, score_label, progress_bar, payload_raw]
    )

if __name__ == "__main__":
    # 自动创建目录防止报错
    for v in VERSION_MAP.values():
        for t in TARGET_MAP.values():
            os.makedirs(LOGS_BASE / v / t, exist_ok=True)
            os.makedirs(RESULTS_BASE / v / t, exist_ok=True)
            
    demo.launch(server_port=7860, share=False)