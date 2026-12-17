// 【模块职责】职责：消息汇总页，把私信会话、新粉丝、社区互动通知三类未读合成一个入口，并提供发起新私信的选人面板。
// 上游：底部导航第 4 个 Tab；各页面的消息红点也指向这里。
// 下游：getConversations、getFollowers / readFollowers、getCommunityNotifications / readCommunityNotifications、getChatUsers、followUser、setFriendRemark；未读数通过 setTabBarBadge 反映到主导航红点。
const api = require('../../接口/接口请求.js');
const haptic = require('../../功能实现/轻震动.js');

// 后端返回 /static/... 相对地址，拼成完整图片地址
function 图片全地址(url) {
  if (!url) return '';
  if (url.indexOf('http') === 0) return url;
  return getApp().globalData.baseUrl.replace(/\/api$/, '') + url;
}

Page({
  data: {
    conversations: [],
    unread: 0,
    followers: [],
    newFans: 0,
    fansSub: '',
    showFans: false,
    loading: true,
    // 发起新私信的选人弹层
    showPicker: false,
    userList: [],
    keyword: '',
    picking: false,
    notices: [],
    noticeUnread: 0,
    showNotices: false
  },

  // 每次显示都重新加载会话、粉丝、通知，并起一个 15 秒的粉丝轮询，页面停留期间能及时发现新粉丝。
  onShow() {
    this.load();
    if (this._粉丝计时) clearInterval(this._粉丝计时);
    this._粉丝计时 = setInterval(() => this.轮询粉丝(), 15000);
  },

  // 离开页面时清掉粉丝轮询定时器，避免后台一直请求。
  onHide() {
    if (this._粉丝计时) {
      clearInterval(this._粉丝计时);
      this._粉丝计时 = null;
    }
  },

  // 定时拉粉丝列表：有人新关注你时弹一次提示，并同步底部导航红点。
  // 方法：15 秒轮询新粉丝，发现新增才提示并刷红点，页面隐藏立刻停表。
  轮询粉丝() {
    api.getFollowers().then(res => {
      const list = (res.data || []).map(u => ({
        ...u,
        avatarFull: 图片全地址(u.avatarUrl),
        avatarText: (u.name || '同').slice(0, 1)
      }));
      const unread = res.unread || 0;
      const fansSub = list.length + ' 位粉丝' + (unread > 0 ? ' · ' + unread + ' 位新粉丝' : '');
      if (unread > this.data.newFans) {
        wx.showToast({ title: '有新粉丝关注了你', icon: 'none' });
      }
      this.setData({ followers: list, newFans: unread, fansSub });
      this.更新红点(this.data.unread, unread, this.data.noticeUnread);
    }).catch(() => {});
  },

  // 一次并行拉三份数据——私信会话、粉丝、社区通知，统一补头像和首字占位；最后把三类未读数加起来刷到“消息”Tab 的红点上。
  // 方法：三类并行：私信会话、粉丝、互动通知一次拉完，未读数相加刷到第 4 个 Tab 红点（超过 99 显示 99+）。
  load() {
    this.setData({ loading: true });
    return Promise.all([
      api.getConversations().catch(() => ({ data: [], unread: 0 })),
      api.getFollowers().catch(() => ({ data: [], unread: 0 })),
      api.getCommunityNotifications().catch(() => ({ data: [], unread: 0 }))
    ]).then(([convRes, fanRes, noticeRes]) => {
      const list = (convRes.data || []).map(item => ({
        ...item,
        avatarFull: 图片全地址(item.avatarUrl),
        avatarText: (item.peerName || '同').slice(0, 1)
      }));
      const followers = (fanRes.data || []).map(u => ({
        ...u,
        avatarFull: 图片全地址(u.avatarUrl),
        avatarText: (u.name || '同').slice(0, 1)
      }));
      const notices = (noticeRes.data || []).map(n => ({
        ...n,
        avatarFull: 图片全地址(n.avatar_url),
        avatarText: (n.nickname || n.username || '同').slice(0, 1),
        typeText: n.type === 'comment' ? '评论了你' : (n.type === 'reply' ? '回复了你' : (n.type === 'follow' ? '关注了你' : '互动通知'))
      }));
      const unread = convRes.unread || 0;
      const newFans = fanRes.unread || 0;
      const noticeUnread = noticeRes.unread || 0;
      const fansSub = followers.length + ' 位粉丝' + (newFans > 0 ? ' · ' + newFans + ' 位新粉丝' : '');
      this.setData({ conversations: list, followers, unread, newFans, noticeUnread, notices, fansSub, loading: false });
      this.更新红点(unread, newFans, noticeUnread);
    }).catch(() => this.setData({ loading: false }));
  },

  // 把私信未读 + 新粉丝 + 通知未读加起来写到第 4 个 Tab 的红点，超过 99 显示 99+，为 0 就清掉红点。
  更新红点(unread, newFans, noticeUnread) {
    try {
      const total = (Number(unread) || 0) + (Number(newFans) || 0) + (Number(noticeUnread) || 0);
      if (total > 0) {
        wx.setTabBarBadge({ index: 3, text: total > 99 ? '99+' : String(total) });
      } else {
        wx.removeTabBarBadge({ index: 3 });
      }
    } catch (e) {
      // tabBar 红点失败不影响页面
    }
  },

  // 打开通知弹层，并把这些通知标记为已读、同步红点。
  打开通知() {
    this.setData({ showNotices: true });
    if (this.data.noticeUnread > 0) {
      api.readCommunityNotifications().then(() => {
        this.setData({ noticeUnread: 0, notices: this.data.notices.map(n => ({ ...n, is_read: 1 })) });
        this.更新红点(this.data.unread, this.data.newFans, 0);
      }).catch(() => {});
    }
  },

  // 关闭通知弹层。
  关闭通知() {
    this.setData({ showNotices: false });
  },

  // 打开粉丝弹层，并把新粉丝标记为已读（本地先去标，后台异步提交）。
  打开粉丝() {
    this.setData({ showFans: true });
    if (this.data.newFans > 0) {
      const followers = this.data.followers.map(x => ({ ...x, isNew: false }));
      this.setData({
        followers,
        newFans: 0,
        fansSub: followers.length + ' 位粉丝'
      });
      this.更新红点(this.data.unread, 0, this.data.noticeUnread);
      api.readFollowers().catch(() => {});
    }
  },

  // 关闭粉丝弹层。
  关闭粉丝() {
    this.setData({ showFans: false });
  },

  // 点某个粉丝进他的同学主页。
  打开粉丝主页(e) {
    const id = Number(e.currentTarget.dataset.id);
    if (!id) return;
    this.setData({ showFans: false });
    wx.navigateTo({
      url: `/页面/同学主页/同学主页?id=${id}`
    });
  },

  // 点某条私信会话进聊天页，带上对方 id 和昵称。
  打开会话(e) {
    const { id, name } = e.currentTarget.dataset;
    wx.navigateTo({
      url: `/页面/私信聊天/私信聊天?peerId=${id}&name=${encodeURIComponent(name || '')}`
    });
  },

  // 打开“选择联系人”弹层并加载可私信的人。
  发起私信() {
    this.setData({ showPicker: true });
    this.加载可私信的人();
  },

  // 关闭选人弹层。
  关闭选人() {
    this.setData({ showPicker: false });
  },

  // 按关键词搜可私信用户，带上关注、互关、能否私信三个状态，前端据此决定是直接进聊天还是先关注。
  加载可私信的人() {
    this.setData({ picking: true });
    api.getChatUsers(this.data.keyword).then(res => {
      const list = (res.data || []).map(u => ({
        ...u,
        following: !!u.following,
        mutual: !!u.mutual,
        canMessage: !!u.canMessage,
        avatarFull: 图片全地址(u.avatarUrl),
        avatarText: (u.name || '同').slice(0, 1)
      }));
      this.setData({ userList: list, picking: false });
    }).catch(() => this.setData({ picking: false }));
  },

  // 搜索框输入同步到 data。
  输入关键词(e) {
    this.setData({ keyword: e.detail.value });
  },

  // 确认搜索：用输入的关键词重新拉一次候选人。
  搜索(e) {
    const kw = (e.detail.value || '').trim();
    this.setData({ keyword: kw });
    this.加载可私信的人();
  },

  // 从会话列表直接进入聊天页并弹出备注框
  打开备注(e) {
    const id = Number(e.currentTarget.dataset.id);
    if (!id) return;
    const name = e.currentTarget.dataset.name || '';
    wx.navigateTo({
      url: `/页面/私信聊天/私信聊天?peerId=${id}&name=${encodeURIComponent(name)}&editRemark=1`
    });
  },

  // 搜索结果里直接关注，关注后这条会话才允许发消息
  关注用户(e) {
    const id = Number(e.currentTarget.dataset.id);
    if (!id) return;
    api.followUser(id).then(res => {
      const userList = this.data.userList.map(u => (
        u.id === id
          ? { ...u, following: !!res.following, mutual: !!res.mutual, canMessage: !!res.following }
          : u
      ));
      this.setData({ userList });
      haptic.light();
      wx.showToast({ title: res.following ? '已关注，可以发私信了' : '已取消关注', icon: 'none' });
    }).catch(() => wx.showToast({ title: '关注失败，稍后再试', icon: 'none' }));
  },

  // 选中某人准备发私信：没关注对方就先提示“先关注才能发私信”，已关注则进聊天页。
  选人(e) {
    const id = Number(e.currentTarget.dataset.id);
    const item = this.data.userList.find(u => u.id === id);
    if (item && !item.following) {
      wx.showToast({ title: '先关注对方，才能发私信', icon: 'none' });
      return;
    }
    const name = (item && item.name) || e.currentTarget.dataset.name || '';
    this.setData({ showPicker: false });
    wx.navigateTo({
      url: `/页面/私信聊天/私信聊天?peerId=${id}&name=${encodeURIComponent(name)}`
    });
  }
});
