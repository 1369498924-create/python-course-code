# -*- coding: utf-8 -*-
"""14.4.1 训练（筛选）函数：初筛 + 帧级细筛，输出视频版权匹配结果。"""
import numpy as np

import config
from similarity import cal_dists
from frame_alignment import get_frame_alignment


def train(vid2features, query_vids, refer_vids,
          query_fid2time, refer_fid2time,
          pre_top_k=config.PRE_TOP_K, frame_top_k=config.FRAME_TOP_K,
          min_sim=config.MIN_SIM, max_step=config.MAX_STEP):
    """对每条侵权短视频检索最可能的版权长视频，并给出对齐时间段。

    Parameters
    ----------
    vid2features : dict[str, np.ndarray]
        视频 id -> L2 归一化后的帧特征矩阵。
    query_vids, refer_vids : list[str]
        待查询短视频、版权长视频 id 列表。
    query_fid2time, refer_fid2time : dict[str, list[float]]
        视频 id -> 帧时间戳（秒）。

    Returns
    -------
    dict[str, tuple]
        query 视频 id -> (匹配 refer 视频, q 起止毫秒, r 起止毫秒, 相似度得分, 对齐帧对)。
    """
    test_query_ans = {}

    for q_vid in query_vids:
        q_feat = vid2features[q_vid]
        q_times = query_fid2time[q_vid]
        q_ans = []

        # ---------- 初筛：按帧最近邻余弦距离之和排序 ----------
        r_scores = []
        for r_vid in refer_vids:
            r_feat = vid2features[r_vid]
            _, _, sorted_dists = cal_dists(q_feat, r_feat)
            # 每帧最近邻距离求和，距离越小越相似
            score = float(np.sum(sorted_dists[:, 0]))
            r_scores.append((score, r_vid))
        r_scores.sort(key=lambda x: x[0])

        # ---------- 细筛：对初筛前 K 个候选做帧级对齐 ----------
        for k, (_, r_vid) in enumerate(r_scores):
            if k >= pre_top_k:
                break
            r_feat = vid2features[r_vid]
            r_times = refer_fid2time[r_vid]
            path_q, path_r, align_score = get_frame_alignment(
                q_feat, r_feat,
                top_K=frame_top_k, min_sim=min_sim, max_step=max_step,
            )
            if len(path_q) > 0:
                time_q = [int(q_times[qf_id] * 1000) for qf_id in path_q]
                time_r = [int(r_times[rf_id] * 1000) for rf_id in path_r]
                q_ans.append((
                    align_score, r_vid,
                    time_q[0], time_q[-1],
                    time_r[0], time_r[-1],
                    list(zip(path_q, path_r)),
                ))

        # 相似度得分高者优先，取最优候选
        q_ans.sort(key=lambda x: x[0], reverse=True)
        if q_ans:
            best = q_ans[0]
            test_query_ans[q_vid] = (
                best[1], (best[2], best[3]), (best[4], best[5]),
                best[0], best[6],
            )
            print(f"[匹配] {q_vid}  ->  {best[1]}  "
                  f"得分={best[0]:.3f}  "
                  f"query[{best[2]}-{best[3]}ms]  refer[{best[4]}-{best[5]}ms]")
        else:
            test_query_ans[q_vid] = (None, None, None, 0.0, [])
            print(f"[未匹配] {q_vid} 未找到相似度达标的版权长视频")

    return test_query_ans
