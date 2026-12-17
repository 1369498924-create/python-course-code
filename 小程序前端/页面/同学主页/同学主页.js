// 【模块职责】职责：看别人的校园饮食主页：资料、统计、隐私可见项、帖子流，并支持关注、私信、设备注。
// 上游：社区帖子作者头像、消息中心粉丝列表、健康档案访客列表。
// 下游：getUserProfile（资料+关系+隐私+帖子）、followUser、setFriendRemark；被对方拉黑时后端返回 403，本页切成不可访问空态。
const api = require('../../接口/接口请求.js');

// 把后端返回的相对图片地址拼成完整地址；已是 http/file/data 开头的原样返回。
function 图片全地址(url) {
  if (!url) return '';
  if (/^(http|https|wxfile|file|data):/i.test(url)) return url;
  const 根地址 = String((getApp().globalData.baseUrl || '')).replace(/\/api\/?$/, '');
  if (!根地址) return url;
  return 根地址 + (url.charAt(0) === '/' ? url : '/' + url);
}

// 隐藏时后端返回 null，前端统一显示“隐藏”，0 仍然正常显示
function 计数文本(value) {
  return value === null || value === undefined ? '隐藏' : String(value);
}

// 关注/粉丝小头像列表：补完整头像地址和首字占位。
function 人物预览(list) {
  return (list || []).map(p => ({
    ...p,
    avatarFull: 图片全地址(p.avatarUrl),
    avatarText: p.avatarText || (p.name || '同').slice(0, 1)
  }));
}

// 收到的赞预览：取图片地址和一句内容摘要（最多 20 字，压掉换行）。
function 点赞预览(list) {
  return (list || []).map(p => ({
    ...p,
    imageFull: 图片全地址(p.imageUrl),
    previewText: (p.content || p.dishName || '一条饮食分享').replace(/\s+/g, ' ').slice(0, 20)
  }));
}

Page({
  data: {
    targetId: 0,
    user: {},
    stats: { postCount: 0, likeReceived: 0, followingCount: 0, fanCount: 0, mutualCount: 0, likedCount: 0 },
    statsText: { followingCount: '0', fanCount: '0', mutualCount: '0', likedCount: '0' },
    privacy: {
      showLikes: true,
      showFollowing: true,
      showFollowers: true,
      allowProfileView: true,
      showUsername: true,
      allowFollow: true
    },
    followingPreview: [],
    followersPreview: [],
    likedPreview: [],
    blocked: false,
    relation: { following: false, followedBy: false, mutual: false, canMessage: false },
    posts: [],
    page: 1,
    size: 10,
    total: 0,
    hasMore: false,
    loading: false,
    followLoading: false,
    showRemark: false,
    remarkInput: '',
    remarkSaving: false
  },

  // 从地址栏取目标用户 id，缺 id 直接提示；有 id 才加载主页。
  onLoad(options) {
    const id = Number(options.id || options.targetId || 0);
    if (!id) {
      wx.showToast({ title: '缺少用户信息', icon: 'none' });
      return;
    }
    this.setData({ targetId: id });
    this.load();
  },

  // 加载主页：一次拿到用户资料、我与 TA 的关系、统计、隐私开关、关注/粉丝/点赞预览和帖子列表；被对方拉黑（403）时切成“主页不可访问”的空态，其余失败只 toast。
  // 方法：聚合 + 隐私：一次拿资料、关系、统计、隐私开关与帖子，被拉黑（403）时切成不可访问空态，而不是弹错误。
  load(append) {
    if (this.data.loading) return;
    const page = append ? this.data.page + 1 : 1;
    this.setData({ loading: true });
    api.getUserProfile(this.data.targetId, { page, size: this.data.size }).then(res => {
      const payload = (res && res.data) ? (res.data.data || res.data) : (res || {});
      const user = payload.user || {};
      const relation = payload.relation || {};
      const stats = payload.stats || {};
      const privacy = payload.privacy || {
        showLikes: true, showFollowing: true, showFollowers: true, allowProfileView: true,
        showUsername: true, allowFollow: true
      };
      const 新帖 = (payload.posts || []).map(p => ({
        ...p,
        imageFull: 图片全地址(p.imageUrl),
        avatarFull: 图片全地址(p.avatarUrl)
      }));
      const posts = append ? this.data.posts.concat(新帖) : 新帖;
      const total = Number(payload.total) || 0;
      const 真名 = user.nickname || user.username || '同学';
      const 显示名 = user.remark || 真名;
      this.setData({
        user: {
          ...user,
          nickname: 真名,
          displayName: 显示名,
          avatarFull: 图片全地址(user.avatarUrl),
          avatarText: user.avatarText || 显示名.slice(0, 1)
        },
        stats,
        statsText: {
          followingCount: 计数文本(stats.followingCount),
          fanCount: 计数文本(stats.fanCount),
          mutualCount: 计数文本(stats.mutualCount),
          likedCount: 计数文本(stats.likedCount)
        },
        privacy: {
          showLikes: !!privacy.showLikes,
          showFollowing: !!privacy.showFollowing,
          showFollowers: !!privacy.showFollowers,
          allowProfileView: !!privacy.allowProfileView,
          showUsername: !!privacy.showUsername,
          allowFollow: !!privacy.allowFollow
        },
        followingPreview: 人物预览(payload.followingPreview),
        followersPreview: 人物预览(payload.followersPreview),
        likedPreview: 点赞预览(payload.likedPreview),
        blocked: false,
        relation: {
          following: !!relation.following,
          followedBy: !!relation.followedBy,
          mutual: !!relation.mutual,
          canMessage: !!relation.canMessage
        },
        posts,
        page,
        total,
        hasMore: posts.length < total,
        loading: false
      });
      wx.setNavigationBarTitle({ title: 显示名 + ' 的主页' });
    }).catch(err => {
      if (err && err.statusCode === 403) {
        this.setData({ blocked: true, loading: false, posts: [], hasMore: false });
        wx.setNavigationBarTitle({ title: '主页不可访问' });
        return;
      }
      this.setData({ loading: false });
      wx.showToast({ title: (err && err.message) || '主页加载失败', icon: 'none' });
    });
  },

  // 触底翻页，按 page+1 追加帖子。
  onReachBottom() {
    if (!this.data.loading && this.data.hasMore) this.load(true);
  },

  // 关注/取关：对方关闭了关注就先提示；成功后同步关系、粉丝数（隐藏状态保持隐藏）和能否私信。
  onFollow() {
    if (this.data.followLoading || !this.data.targetId) return;
    if (!this.data.privacy.allowFollow && !this.data.relation.following) {
      wx.showToast({ title: 'TA 关闭了关注', icon: 'none' });
      return;
    }
    this.setData({ followLoading: true });
    api.followUser(this.data.targetId).then(res => {
      const following = !!res.following;
      const oldFan = this.data.stats.fanCount;
      const fanCount = oldFan === null || oldFan === undefined
        ? oldFan
        : Math.max(0, Number(oldFan || 0) + (following ? 1 : -1));
      this.setData({
        relation: { ...this.data.relation, following, canMessage: following, mutual: following && this.data.relation.followedBy },
        stats: { ...this.data.stats, fanCount },
        statsText: { ...this.data.statsText, fanCount: 计数文本(fanCount) },
        followLoading: false
      });
      wx.showToast({ title: following ? '已关注' : '已取关', icon: 'none' });
    }).catch(err => {
      this.setData({ followLoading: false });
      wx.showToast({ title: (err && err.message) || '操作失败', icon: 'none' });
    });
  },

  // 进私信页聊；不能私信时提示先关注。
  goChat() {
    if (!this.data.relation.canMessage) {
      wx.showToast({ title: '先关注 TA 才能发私信', icon: 'none' });
      return;
    }
    wx.navigateTo({
      url: `/页面/私信聊天/私信聊天?peerId=${this.data.targetId}&name=${encodeURIComponent(this.data.user.nickname || '')}`
    });
  },

  // 有上一页就返回，没有（比如从分享卡片直接进来）就切到社区 Tab。
  返回上一页() {
    const pages = getCurrentPages();
    if (pages.length > 1) {
      wx.navigateBack();
    } else {
      wx.switchTab({ url: '/页面/营养社区/营养社区' });
    }
  },

  // 点图片全屏预览。
  previewImage(e) {
    const url = e.currentTarget.dataset.url;
    if (!url) return;
    wx.previewImage({ current: url, urls: [url] });
  },

  // 给好友设置备注；备注只对自己显示，留空恢复对方原昵称
  编辑备注() {
    if (!this.data.relation.following) {
      wx.showToast({ title: '先关注 TA 才能设置备注', icon: 'none' });
      return;
    }
    this.setData({
      showRemark: true,
      remarkInput: this.data.user.remark || ''
    });
  },

  // 关闭备注弹层并清空输入。
  取消备注() {
    this.setData({ showRemark: false, remarkInput: '' });
  },

  // 备注输入同步。
  输入备注(e) {
    this.setData({ remarkInput: e.detail.value });
  },

  // 保存备注：最多 50 字，留空等于恢复对方原昵称；保存后标题栏和头像首字一起更新。
  保存备注() {
    if (this.data.remarkSaving) return;
    const remark = String(this.data.remarkInput || '').trim();
    if (remark.length > 50) {
      wx.showToast({ title: '备注最多 50 个字', icon: 'none' });
      return;
    }
    this.setData({ remarkSaving: true });
    api.setFriendRemark(this.data.targetId, remark).then(res => {
      const saved = (res && res.remark) || '';
      const 真名 = this.data.user.nickname || '同学';
      const 显示名 = saved || 真名;
      this.setData({
        user: { ...this.data.user, remark: saved, displayName: 显示名, avatarText: 显示名.slice(0, 1) },
        showRemark: false,
        remarkInput: '',
        remarkSaving: false
      });
      wx.setNavigationBarTitle({ title: 显示名 + ' 的主页' });
      wx.showToast({ title: saved ? '备注已保存' : '已恢复原昵称', icon: 'none' });
    }).catch(err => {
      this.setData({ remarkSaving: false });
      wx.showToast({ title: (err && err.message) || '保存备注失败', icon: 'none' });
    });
  },

  // 转发这个人的主页，路径带上 id。
  onShareAppMessage() {
    return {
      title: `${this.data.user.nickname || '同学'}的校园饮食主页`,
      path: `/页面/同学主页/同学主页?id=${this.data.targetId}`
    };
  }
});
