# -*- coding: utf-8 -*-
"""14.3.4 帧级相似度匹配：基于有向无环图最长路径的帧对齐。

对相似度达到阈值的帧对建立 DAG 节点，按“时间序号均递增且跨度不超过 max_step”
连接有向边，求最长路径作为两个视频之间的帧级对齐序列。
"""
import networkx as nx

from similarity import cal_dists


def get_frame_alignment(query_features, refer_features,
                        top_K=5, min_sim=0.80, max_step=10):
    """计算两段视频关键帧之间的最优对齐路径。

    Parameters
    ----------
    query_features, refer_features : np.ndarray
        L2 归一化后的帧特征，形状分别为 (nq, d)、(nr, d)。
    top_K : int
        每个 query 帧保留的候选参考帧数量。
    min_sim : float
        接受一对帧匹配所需的最低余弦相似度。
    max_step : int
        相邻对齐帧在两个视频内允许的最大序号跨度。

    Returns
    -------
    path_query : list[int]
        对齐路径上 query 帧序号。
    path_refer : list[int]
        对齐路径上 refer 帧序号。
    score : float
        对齐路径上帧相似度之和。
    """
    node_pair2id = {}
    node_id2pair = {}
    node_id2pair[0] = (-1, -1)          # 虚拟源点
    node_pair2id[(-1, -1)] = 0
    node_num = 1

    DG = nx.DiGraph()
    DG.add_node(0)

    idxs, unsorted_dists, sorted_dists = cal_dists(query_features, refer_features)
    nq, nr = query_features.shape[0], refer_features.shape[0]

    # 1) 为相似度达标的帧对建立节点
    for qf_idx in range(nq):
        for i in range(top_K):
            rf_idx = int(idxs[qf_idx][i])
            sim = 1.0 - sorted_dists[qf_idx][i]
            if sim < min_sim:
                break
            node_id2pair[node_num] = (qf_idx, rf_idx)
            node_pair2id[(qf_idx, rf_idx)] = node_num
            DG.add_node(node_num)
            node_num += 1

    # 2) 虚拟汇点
    sink_pair = (nq, nr)
    node_id2pair[node_num] = sink_pair
    node_pair2id[sink_pair] = node_num
    DG.add_node(node_num)
    sink_id = node_num
    node_num += 1

    # 3) 节点间连边：时间序号均递增，且跨度不超过 max_step
    for i in range(0, node_num - 1):
        for j in range(i + 1, node_num - 1):
            pair_i = node_id2pair[i]
            pair_j = node_id2pair[j]
            if (pair_j[0] > pair_i[0] and pair_j[1] > pair_i[1]
                    and pair_j[0] - pair_i[0] <= max_step
                    and pair_j[1] - pair_i[1] <= max_step):
                qf_idx, rf_idx = pair_j
                DG.add_edge(i, j, weight=1.0 - unsorted_dists[qf_idx][rf_idx])

    # 4) 内部节点 -> 汇点
    for i in range(0, node_num - 1):
        pair_i = node_id2pair[i]
        pair_j = node_id2pair[sink_id]
        if (pair_j[0] > pair_i[0] and pair_j[1] > pair_i[1]
                and pair_j[0] - pair_i[0] <= max_step
                and pair_j[1] - pair_i[1] <= max_step):
            DG.add_edge(i, sink_id, weight=0.0)

    # 5) DAG 最长路径
    longest_path = nx.dag_longest_path(DG)
    if 0 in longest_path:
        longest_path.remove(0)
    if sink_id in longest_path:
        longest_path.remove(sink_id)

    path_query = [node_id2pair[node_id][0] for node_id in longest_path]
    path_refer = [node_id2pair[node_id][1] for node_id in longest_path]

    score = 0.0
    for qf_idx, rf_idx in zip(path_query, path_refer):
        score += 1.0 - unsorted_dists[qf_idx][rf_idx]
    return path_query, path_refer, float(score)
