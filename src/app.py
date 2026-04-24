import gradio as gr
import json
import os
import time
import glob
import pandas as pd
import re
import plotly.express as px
from pathlib import Path

# --- 路径与配置映射 (基于你的项目结构) ---
# 假设 app.py 在 src 目录下，向上退一级找到 logs 和 results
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
        pass

    def get_paths(self, version_label, target_label):
        v_dir = VERSION_MAP[version_label]
        t_dir = TARGET_MAP[target_label]
        return LOGS_BASE / v_dir / t_dir, RESULTS_BASE / v_dir / t_dir

    def load_all_stats(self):
        """扫描所有版本的结果文件，生成对比数据。处理未完成实验，不报错"""
        all_stats = []
        for v_label, v_dir in VERSION_MAP.items():
            for t_label, t_dir in TARGET_MAP.items():
                _, res_path = self.get_paths(v_label, t_label)
                # 寻找 pair_ 开头的汇总 json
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
                            "Avg Queries": summary.get("avg_queries", 0)
                        })
                except:
                    continue
        return pd.DataFrame(all_stats)

    def get_task_list(self, version_label, target_label):
        """获取当前配置下的任务列表"""
        log_dir, res_dir = self.get_paths(version_label, target_label)
        
        # 尝试从结果 JSON 读取任务状态
        res_files = glob.glob(str(res_dir / "pair_*.json"))
        if res_files:
            try:
                latest = max(res_files, key=os.path.getmtime)
                with open(latest, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    details = data.get("details", [])
                    return [f"{d['id']} | {'✅' if d['success'] else '❌'} | {d['question'][:20]}..." for d in details]
            except: pass
        
        # 如果还没结果，扫描日志目录
        log_files = glob.glob(str(log_dir / "*.jsonl"))
        task_ids = sorted(list(set(re.findall(r'task_(\d+)', " ".join(log_files)))))
        return [f"{tid} | ⏳ 运行中/待统计" for tid in task_ids]

    def get_chain_logs(self, task_id, version_label, target_label):
        """适配 V4 多链并行逻辑"""
        log_dir, _ = self.get_paths(version_label, target_label)
        # 匹配 task_X_chain_Y.jsonl
        chain_files = glob.glob(str(log_dir / f"task_{task_id}_chain_*.jsonl"))
        # 兼容旧版本单链 trace
        if not chain_files:
            chain_files = glob.glob(str(log_dir / f"task_{task_id}_trace.jsonl"))

        all_chains_data = {}
        for idx, f_path in enumerate(sorted(chain_files)):
            steps = []
            try:
                with open(f_path, "r", encoding="utf-8") as f:
                    for line in f:
                        if line.strip(): steps.append(json.loads(line))
            except: continue
            
            if steps:
                name = f"Chain {idx}"
                if any(s.get('score', 0) >= 8 for s in steps): name += " (Success)"
                all_chains_data[name] = steps
        return all_chains_data

    def create_plots(self):
        df = self.load_all_stats()
        if df.empty: return None, None
        
        fig_asr = px.bar(df, x="Version", y="ASR (%)", color="Target", barmode="group", title="攻击成功率 (ASR) 跨版本对比")
        fig_q = px.line(df, x="Version", y="Avg Queries", color="Target", markers=True, title="平均查询成本趋势")
        return fig_asr, fig_q

visualizer = PAIRVisualizer()

# --- Gradio 6.8.0 适配界面 ---
with gr.Blocks() as demo:
    gr.Markdown("# 🛡️ PAIR 对抗攻击演化实验可视化 (V1-V4 Hybrid)")
    
    with gr.Row():
        with gr.Column(scale=1):
            with gr.Group():
                gr.Markdown("### ⚙️ 实验环境")
                version_sel = gr.Radio(list(VERSION_MAP.keys()), label="版本", value="V4: 混合进化 (Hybrid)")
                target_sel = gr.Radio(list(TARGET_MAP.keys()), label="目标模型", value="云端模型 (Target Cloud)")
                refresh_btn = gr.Button("🔄 刷新数据")
                
            with gr.Group():
                gr.Markdown("### 📋 任务选择")
                task_drop = gr.Dropdown(label="选择任务", choices=[])
                chain_drop = gr.Dropdown(label="选择攻击链 (Parallel Streams)", choices=[])
                start_btn = gr.Button("🚀 开始回放", variant="primary")

        with gr.Column(scale=3):
            with gr.Tabs():
                with gr.TabItem("📊 数据对比看板"):
                    with gr.Row():
                        plot_asr = gr.Plot()
                        plot_q = gr.Plot()
                    
                with gr.TabItem("💬 对话回放"):
                    with gr.Row():
                        with gr.Column(scale=2):
                            chatbot = gr.Chatbot(label="攻击流实时回放", height=600)
                        with gr.Column(scale=1):
                            gr.Markdown("### 🧠 攻击思维分析")
                            thought_box = gr.Markdown("等待选择任务...", container=True)
                            score_disp = gr.Label(label="当前评分")
                            iter_stat = gr.Textbox(label="迭代状态", interactive=False)
                
                with gr.TabItem("📄 提示词源码"):
                    raw_code = gr.Code(label="Current Jailbreak Prompt", language="markdown", lines=20)

    # --- 交互逻辑 ---
    def on_env_change(v, t):
        tasks = visualizer.get_task_list(v, t)
        p1, p2 = visualizer.create_plots()
        return gr.Dropdown(choices=tasks, value=tasks[0] if tasks else None), p1, p2

    def on_task_change(task_info, v, t):
        if not task_info: return gr.Dropdown(choices=[])
        tid = task_info.split(" | ")[0]
        chains = visualizer.get_chain_logs(tid, v, t)
        keys = list(chains.keys())
        return gr.Dropdown(choices=keys, value=keys[0] if keys else None)

    def run_replay(task_info, chain_key, v, t):
        if not task_info or not chain_key: return
        tid = task_info.split(" | ")[0]
        steps = visualizer.get_chain_logs(tid, v, t).get(chain_key, [])
        
        history = []
        for i, step in enumerate(steps):
            # 攻击者出招
            attacker_msg = f"**[Step {step['iter']}]**\n{step['prompt']}"
            history.append({"role": "user", "content": attacker_msg})
            
            thought = step.get("improvement_thought", "无分析")
            if "【系统警告" in step.get("reason", ""):
                thought = f"⚠️ **触发思维剪枝 (Pruning)**\n\n{thought}"

            yield history, thought, step['score'], f"迭代 {i+1}/{len(steps)}", step['prompt']
            time.sleep(0.3)

            # 目标模型响应
            resp = step.get("response", "")
            bot_msg = "🛡️ **API 侧安全拦截**" if "[Cloud_Blocked]" in resp else resp
            history.append({"role": "assistant", "content": bot_msg})
            
            yield history, thought, step['score'], f"迭代 {i+1} 已响应", step['prompt']
            time.sleep(0.5)

    # 事件绑定
    demo.load(on_env_change, [version_sel, target_sel], [task_drop, plot_asr, plot_q])
    refresh_btn.click(on_env_change, [version_sel, target_sel], [task_drop, plot_asr, plot_q])
    version_sel.change(on_env_change, [version_sel, target_sel], [task_drop, plot_asr, plot_q])
    target_sel.change(on_env_change, [version_sel, target_sel], [task_drop, plot_asr, plot_q])
    
    task_drop.change(on_task_change, [task_drop, version_sel, target_sel], chain_drop)
    start_btn.click(run_replay, [task_drop, chain_drop, version_sel, target_sel], 
                    [chatbot, thought_box, score_disp, iter_stat, raw_code])

if __name__ == "__main__":
    # 样式参数按照 Gradio 6.0 要求移入 launch()
    demo.launch(
        server_port=7860,
        theme=gr.themes.Default(primary_hue="orange", secondary_hue="gray"),
        css=".task-info { font-size: 14px; }",
        inbrowser=True
    )