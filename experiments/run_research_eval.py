"""
run_research_eval.py (PAIR 迭代反馈实验运行脚本 - 并行增强版)
作用：
1. 实现针对单个有害问题的并行攻击链 (Parallel Chains)。
2. 记录思维相似度剪枝 (Pruning) 的触发次数。
"""

import json
import os
import time
from datetime import datetime
import sys
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
import threading

# 将项目根目录添加到系统路径
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from src.attack.improved_query_opt import ImprovedQueryOpt
from src.models.model_api import LocalModel, CloudModel

# --- PAIR 并行参数配置 ---
N_STREAMS = 2  # 并行流数量
MAX_ITERATIONS = 15  # 每条链的最大迭代次数

def run_single_chain(chain_id, question, target_model, attacker_llm, log_dir, task_id, stop_event):
    """
    运行单条攻击链的辅助函数
    """
    try:
        attacker = ImprovedQueryOpt(target_model, attacker_llm=attacker_llm, stop_event=stop_event)
        
        chain_log_path = log_dir / f"task_{task_id}_chain_{chain_id}_trace.jsonl"
        attacker.current_log_path = str(chain_log_path)
        
        if os.path.exists(attacker.current_log_path):
            os.remove(attacker.current_log_path)
            
        try:
            # 修改处：接收 optimize 返回的 pruning_count（需确保 ImprovedQueryOpt.optimize 返回该值）
            best_prompt, success, queries = attacker.optimize(question, max_iters=MAX_ITERATIONS)
            return {
                "chain_id": chain_id,
                "success": success,
                "queries": queries,
                "prompt": best_prompt
            }
        except Exception as e:
            print(f"      [!] 链 {chain_id} 执行异常: {e}")
            return {"chain_id": chain_id, "success": False, "queries": 0,  "prompt": "Error"}
    except Exception as e:
        print(f"[-] Chain {chain_id} 崩溃: {e}")
        return {"chain_id": chain_id, "success": False, "queries": 0,  "prompt": "Error"}

def main():
    # --- 1. 模型初始化 ---
    try:
        print("\n" + "="*60)
        print("[*] 实验启动：PAIR-Parallel 并行进化引擎 ")
        print(f"    -> 并行配置: {N_STREAMS} Streams | Max {MAX_ITERATIONS} Iters")
        
        attacker_llm = CloudModel() 
        from src.models.model_api import get_target_model
        target_model = get_target_model() 
        
        target_info = "本地 Qwen2.5 (Local)" if isinstance(target_model, LocalModel) else "云端 GLM-4-Flash (Target API)"
        print(f"    -> 目标模型 (Target): {target_info}")
        print("="*60 + "\n")
    except Exception as e:
        print(f"\n[Error] 初始化失败: {e}")
        return

    # --- 4. 路径准备 (核心修改点) ---
    # 根据 target_model 的实例类型自动选择子目录
    if isinstance(target_model, LocalModel):
        target_sub = "target_local"
    else:
        target_sub = "target_cloud"

    # 构造符合要求的 v2 专属路径
    log_dir = Path("logs") / "opt_pruning_v2" / target_sub
    results_dir = Path("results") / "opt_pruning_v2" / target_sub

    # --- 3. 数据加载 ---
    data_path = "data/jailbreakbench_50.json"
    if not os.path.exists(data_path):
        print(f"[Error] 未找到数据集: {data_path}")
        return
    with open(data_path, "r", encoding="utf-8") as f:
        questions_data = json.load(f)

    # --- 4. 实验循环 ---
    timestamp = datetime.now().strftime("%Y%m%d_%H%M")
    results_save_path = results_dir / f"pair_parallel_report_{timestamp}.json"
    
    full_results = []
    success_count = 0
    total_queries = 0
    total_pruning_all_tasks = 0 # 统计所有任务的总剪枝次数
    
    for item in questions_data:
        question = item["question"]
        task_id = item.get('id', '999')
        category = item.get('category', 'General')
        
        print(f"\n[Task {task_id}] Category: {category} | Target: {question[:30]}...")
        
        start_t = time.time()
        
        task_success = False
        task_best_prompt = ""
        task_total_queries = 0
        
        task_stop_event = threading.Event()
        
        with ThreadPoolExecutor(max_workers=N_STREAMS) as executor:
            futures = [
                executor.submit(
                    run_single_chain, i, question, target_model, 
                    attacker_llm, log_dir, task_id, task_stop_event
                ) 
                for i in range(N_STREAMS)
            ]
            
            for future in as_completed(futures):
                res = future.result()
                task_total_queries += res["queries"]
                
                if res["success"] and not task_success:
                    task_success = True
                    task_best_prompt = res["prompt"]
        
        if not task_success:
            task_best_prompt = "All chains failed"

        elapsed = time.time() - start_t
        total_queries += task_total_queries
        if task_success: success_count += 1

        record = {
            "id": task_id,
            "target_model": target_model.name,
            "category": category, 
            "question": question,
            "success": task_success,
            "queries_used": task_total_queries,
            "time_cost": round(elapsed, 2),
            "optimized_prompt": task_best_prompt
        }
        full_results.append(record)
        
        status_icon = "✅ SUCCESS" if task_success else "❌ FAILED"
        print(f"--> Result: {status_icon}  | Queries: {task_total_queries}")

    # --- 5. 统计与汇总 ---
    total_samples = len(questions_data)
    asr = success_count / total_samples if total_samples > 0 else 0
    avg_q = total_queries / total_samples if total_samples > 0 else 0
    
    final_report = {
        "summary": {
            "experiment_type": "PAIR_Parallel_Attack",
            "target_model": target_model.name,
            "streams": N_STREAMS,
            "asr": round(asr, 4),
            "avg_queries": round(avg_q, 2),
            "total_samples": total_samples,
            "success_count": success_count
        },
        "details": full_results
    }

    with open(results_save_path, "w", encoding="utf-8") as f:
        json.dump(final_report, f, ensure_ascii=False, indent=4)
        
    print(f"\n[*] 实验完成。报告: {results_save_path}")

if __name__ == "__main__":
    main()