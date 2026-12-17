// 【模块职责】职责：隐私开关（主页是否可访问、是否显示点赞/关注/粉丝/用户名、是否允许关注、隐身访问）、访客清空、缓存清理、改密码、绑定微信、订阅消息、注销账号。
// 上游：健康档案右上角设置入口。
// 下游：getPrivacySettings / updatePrivacySettings、getProfileVisitors / clearProfileVisitors、getWechatBindings / bindWechat、getNotificationConfig / saveNotificationSubscriptions、changePassword、deleteAccount。
const api = require('../../接口/接口请求.js');
const haptic = require('../../功能实现/轻震动.js');

Page({
  data: {
    loading: true,
    saving: false,
    saveState: 'idle',
    saveHint: '开关会自动保存',
    settings: {
      showLikes: true,
      showFollowing: true,
      showFollowers: true,
      allowProfileView: true,
      showUsername: true,
      allowFollow: true,
      incognito: false
    },
    visitorCount: 0,
    visitorText: '—',
    visitorFlash: false,
    cacheText: '—',
    security: { username: '', hasWechat: false },
    notification: { enabled: false, templates: [], missing: [] },
    notifyAccepted: {},
    showPwdModal: false,
    oldPwd: '',
    newPwd: '',
    confirmPwd: ''
  },

  // 进页面并行拉五块数据：隐私开关、访客数、本地缓存大小、账号安全（是否绑微信）、订阅消息模板状态。
  onLoad() {
    wx.setNavigationBarTitle({ title: '隐私与设置' });
    this.loadSettings();
    this.loadVisitors();
    this.readCache();
    this.loadSecurity();
    this.loadNotification();
  },

  // 离开页面清掉“保存成功提示回退”和“访客数字闪动”两个定时器。
  onUnload() {
    if (this.saveTimer) clearTimeout(this.saveTimer);
    if (this.visitorTimer) clearTimeout(this.visitorTimer);
  },

  // 读取隐私开关（点赞/关注/粉丝可见、主页可访问、显示用户名、允许关注、隐身），失败时把提示条切成错误态。
  loadSettings() {
    this.setData({ loading: true, saveState: 'idle', saveHint: '读取你的设置…' });
    api.getPrivacySettings().then(res => {
      const data = (res && res.data) ? res.data : (res || {});
      this.setData({
        settings: {
          showLikes: !!data.showLikes,
          showFollowing: !!data.showFollowing,
          showFollowers: !!data.showFollowers,
          allowProfileView: !!data.allowProfileView,
          showUsername: !!data.showUsername,
          allowFollow: !!data.allowFollow,
          incognito: !!data.incognito
        },
        loading: false,
        saveState: 'idle',
        saveHint: '开关会自动保存'
      });
    }).catch(err => {
      this.setData({ loading: false, saveState: 'error', saveHint: '读取失败，请重新进入' });
      wx.showToast({ title: (err && err.message) || '设置读取失败', icon: 'none' });
    });
  },

  // 拉主页访客人数（只要总数，size=1 省流量），有访客时数字闪一下，加载失败显示破折号。
  loadVisitors() {
    api.getProfileVisitors({ page: 1, size: 1 }).then(res => {
      const count = Number(res && res.visitorCount) || 0;
      this.setData({
        visitorCount: count,
        visitorText: count > 0 ? count + ' 人' : '暂无记录'
      }, () => {
        if (count > 0) this.pulseVisitor();
      });
    }).catch(() => {
      this.setData({ visitorText: '—' });
    });
  },

  // 访客数字的高亮闪动动画：先复位，50ms 后点亮，720ms 后熄灭。
  pulseVisitor() {
    if (this.visitorTimer) clearTimeout(this.visitorTimer);
    this.setData({ visitorFlash: false });
    setTimeout(() => {
      this.setData({ visitorFlash: true });
      this.visitorTimer = setTimeout(() => this.setData({ visitorFlash: false }), 720);
    }, 50);
  },

  // 点开关：加载中或正在保存时忽略；关“允许关注”“主页可访问”这两个敏感项要先弹二次确认，其余项直接保存。
  onToggle(e) {
    if (this.data.loading || this.data.saving) return;
    const key = e.currentTarget.dataset.key;
    if (!key || !(key in this.data.settings)) return;

    haptic.light();
    const nextValue = !this.data.settings[key];
    if (key === 'allowFollow' && !nextValue) {
      wx.showModal({
        title: '关闭新关注？',
        content: '关闭后，新的同学不能再关注你；已经关注你的人会保留，仍然可以继续给你发私信。',
        confirmText: '确认关闭',
        confirmColor: '#9a3f32',
        cancelText: '再想想',
        success: res => {
          if (res.confirm) this.saveOne(key, nextValue);
        }
      });
      return;
    }
    if (key === 'allowProfileView' && !nextValue) {
      wx.showModal({
        title: '关闭主页访问？',
        content: '关闭后，其他同学将无法打开你的主页，也看不到你的饮食分享。',
        confirmText: '确认关闭',
        confirmColor: '#9a3f32',
        cancelText: '再想想',
        success: res => {
          if (res.confirm) this.saveOne(key, nextValue);
        }
      });
      return;
    }
    this.saveOne(key, nextValue);
  },

  // 保存单个开关：乐观更新界面，失败整体回滚成保存前的状态并提示，成功显示“已保存到云端”并在 1.8 秒后自动回到常规提示。
  // 方法：乐观更新：先改界面再请求，失败整体回滚成保存前状态并提示，避免开关看起来点了却没生效。
  saveOne(key, value) {
    const previous = { ...this.data.settings };
    const next = { ...this.data.settings, [key]: value };
    if (this.saveTimer) clearTimeout(this.saveTimer);
    this.setData({ settings: next, saving: true, saveState: 'saving', saveHint: '正在保存…' });

    api.updatePrivacySettings(next).then(res => {
      const data = (res && res.data) ? res.data : (res || {});
      const settings = {
        showLikes: !!data.showLikes,
        showFollowing: !!data.showFollowing,
        showFollowers: !!data.showFollowers,
        allowProfileView: !!data.allowProfileView,
        showUsername: !!data.showUsername,
        allowFollow: !!data.allowFollow,
        incognito: !!data.incognito
      };
      this.setData({ settings, saving: false, saveState: 'saved', saveHint: '已保存到云端' });
      this.saveTimer = setTimeout(() => {
        if (this.data.saveState === 'saved') {
          this.setData({ saveState: 'idle', saveHint: '开关会自动保存' });
        }
      }, 1800);
    }).catch(err => {
      this.setData({ settings: previous, saving: false, saveState: 'error', saveHint: '保存失败，已还原' });
      wx.showToast({ title: (err && err.message) || '保存失败', icon: 'none' });
    });
  },

  // 清空访客记录：没有记录就提示；有记录先确认（说明不可恢复），清完后人数归零并提示。
  清空访客() {
    if (this.data.saving) return;
    if (!this.data.visitorCount) {
      wx.showToast({ title: '还没有访客记录', icon: 'none' });
      return;
    }
    wx.showModal({
      title: '清空访客记录？',
      content: '会删除所有访问过你主页的足迹和次数，访客人数归零。此操作不可恢复。',
      confirmText: '清空',
      confirmColor: '#9a3f32',
      cancelText: '取消',
      success: res => {
        if (!res.confirm) return;
        haptic.light();
        wx.showLoading({ title: '清空中…', mask: true });
        api.clearProfileVisitors().then(() => {
          wx.hideLoading();
          this.setData({ visitorCount: 0, visitorText: '暂无记录' }, () => this.pulseVisitor());
          haptic.success();
          wx.showToast({ title: '访客记录已清空', icon: 'none' });
        }).catch(err => {
          wx.hideLoading();
          wx.showToast({ title: (err && err.message) || '清空失败', icon: 'none' });
        });
      }
    });
  },

  // 清理本地临时缓存：保留 token 和 userInfo 不删（不掉登录），只删其它本地键，清完刷新缓存大小显示。
  onClearCache() {
    const info = wx.getStorageInfoSync ? wx.getStorageInfoSync() : { keys: [] };
    const keys = (info.keys || []).filter(k => k !== 'token' && k !== 'userInfo');
    if (!keys.length) {
      wx.showToast({ title: '没有可清理的缓存', icon: 'none' });
      return;
    }
    wx.showModal({
      title: '清理临时缓存',
      content: '只清理本地临时数据，不会退出登录，也不会删除云端记录。',
      confirmText: '清理',
      confirmColor: '#1D5838',
      success: res => {
        if (!res.confirm) return;
        keys.forEach(k => {
          try { wx.removeStorageSync(k); } catch (e) {}
        });
        this.readCache();
        haptic.light();
        wx.showToast({ title: '缓存已清理', icon: 'success' });
      }
    });
  },

  // 读本地缓存占用，超过 1024KB 显示成 MB。
  readCache() {
    try {
      const info = wx.getStorageInfoSync();
      const kb = Number(info.currentSize) || 0;
      this.setData({ cacheText: kb >= 1024 ? (kb / 1024).toFixed(1) + ' MB' : kb + ' KB' });
    } catch (e) {
      this.setData({ cacheText: '—' });
    }
  },

  // 空函数，用来吞掉弹层遮罩上的点击/滚动。
  noop() {},

  // 密码弹层里的通用输入：按 data-field 写回字段。
  onInput(e) {
    const field = e.currentTarget.dataset.field;
    if (field) this.setData({ [field]: e.detail.value });
  },

  // 读账号安全信息：登录账号名、是否已绑微信。
  loadSecurity() {
    api.getWechatBindings().then(res => {
      const data = (res && res.data) || res || {};
      this.setData({ security: { username: data.username || '', hasWechat: !!data.hasWechat } });
    }).catch(() => {});
  },

  // 读订阅消息配置：可用的模板列表、后端是否启用、每个模板当前是否已授权，转成按模板 ID 索引的勾选态。
  loadNotification() {
    api.getNotificationConfig().then(res => {
      const data = (res && res.data) || res || {};
      const accepted = data.subscriptions || {};
      const notifyAccepted = {};
      (data.templates || []).forEach(item => {
        notifyAccepted[item.templateId] = !!accepted[item.templateId];
      });
      this.setData({ notification: data, notifyAccepted });
    }).catch(() => {});
  },

  // 打开改密码弹层并清空三个输入框。
  openPwdModal() {
    this.setData({ showPwdModal: true, oldPwd: '', newPwd: '', confirmPwd: '' });
  },

  // 关闭改密码弹层。
  closePwdModal() {
    this.setData({ showPwdModal: false });
  },

  // 提交改密码：原密码和新密码必填、两次新密码一致，成功后关闭弹层并给成功震动。
  submitPassword() {
    const { oldPwd, newPwd, confirmPwd } = this.data;
    if (!oldPwd || !newPwd) {
      wx.showToast({ title: '请填写原密码和新密码', icon: 'none' });
      return;
    }
    if (newPwd !== confirmPwd) {
      wx.showToast({ title: '两次新密码不一致', icon: 'none' });
      return;
    }
    api.changePassword({ oldPassword: oldPwd, newPassword: newPwd }).then(() => {
      this.setData({ showPwdModal: false });
      haptic.success();
      wx.showToast({ title: '密码已修改', icon: 'success' });
    }).catch(err => {
      wx.showToast({ title: (err && err.message) || '修改失败', icon: 'none' });
    });
  },

  // 绑定微信：已绑过直接提示；先查后端微信是否可用（不可用弹窗说明要配 AppID/Secret），再 wx.login 拿 code 换绑定。
  bindWechat() {
    if (this.data.security.hasWechat) {
      wx.showToast({ title: '当前账号已绑定微信', icon: 'none' });
      return;
    }
    api.getWechatStatus().then(status => {
      if (!status.enabled) {
        wx.showModal({ title: '微信绑定暂不可用', content: '后端尚未配置小程序 AppID / Secret，配置后即可绑定。', showCancel: false });
        return;
      }
      wx.login({
        success: login => {
          if (!login.code) return;
          api.bindWechat(login.code).then(() => {
            this.setData({ 'security.hasWechat': true });
            wx.showToast({ title: '微信已绑定', icon: 'success' });
          }).catch(err => {
            wx.showToast({ title: (err && err.message) || '绑定失败', icon: 'none' });
          });
        }
      });
    }).catch(() => {});
  },

  // 开关某个订阅消息：后端未启用就弹窗说明要先在公众平台建模板；启用则调 wx.requestSubscribeMessage 拿用户授权结果，再把“要/不要”存到后端。
  // 方法：订阅授权：调 wx.requestSubscribeMessage 拿用户逐项“允许/拒绝”，再把结果存到后端，推送只发给同意的人。
  toggleNotify(e) {
    const scene = e.currentTarget.dataset.scene;
    const templateId = e.currentTarget.dataset.id;
    if (!scene || !templateId) return;
    if (!this.data.notification.enabled) {
      wx.showModal({ title: '订阅消息未启用', content: '需要先在微信公众平台创建订阅消息模板，并把模板 ID 填入后端 .env。', showCancel: false });
      return;
    }
    wx.requestSubscribeMessage({
      tmplIds: [templateId],
      success: res => {
        const accepted = res[templateId] === 'accept';
        const item = (this.data.notification.templates || []).find(x => x.templateId === templateId);
        api.saveNotificationSubscriptions([{
          templateId, scene: scene || (item && item.scene), accepted
        }]).then(() => {
          this.setData({ ['notifyAccepted.' + templateId]: accepted });
          wx.showToast({ title: accepted ? '已开启提醒' : '未授权提醒', icon: 'none' });
        }).catch(err => {
          wx.showToast({ title: (err && err.message) || '保存失败', icon: 'none' });
        });
      },
      fail: () => wx.showToast({ title: '没有完成微信授权', icon: 'none' })
    });
  },

  // 注销账号：先弹可编辑弹窗要求输入密码，再二次确认（说明数据不可恢复），成功后清掉本地 token 和用户信息并跳登录页。
  deleteAccount() {
    wx.showModal({
      title: '注销账号？',
      editable: true,
      placeholderText: '输入登录密码确认',
      content: '',
      confirmText: '继续注销',
      confirmColor: '#9a3f32',
      success: res => {
        if (!res.confirm) return;
        const password = (res.content || '').trim();
        if (!password) {
          wx.showToast({ title: '请输入密码', icon: 'none' });
          return;
        }
        wx.showModal({
          title: '最后确认',
          content: '注销后账号、饮食记录、徽章和社区内容会立即删除，无法恢复。',
          confirmText: '确认注销',
          confirmColor: '#9a3f32',
          success: second => {
            if (!second.confirm) return;
            api.deleteAccount(password).then(() => {
              wx.removeStorageSync('token');
              wx.removeStorageSync('userInfo');
              wx.showToast({ title: '账号已注销', icon: 'none' });
              setTimeout(() => wx.reLaunch({ url: '/页面/登录/登录' }), 800);
            }).catch(err => {
              wx.showToast({ title: (err && err.message) || '注销失败', icon: 'none' });
            });
          }
        });
      }
    });
  },

  // 去主页装扮页换主题。
  打开主题装扮() {
    haptic.light();
    wx.navigateTo({ url: '/页面/主页装扮/主页装扮' });
  },

  // 打开隐私政策页。
  openAgreement() {
    haptic.light();
    wx.navigateTo({ url: '/页面/隐私政策/隐私政策' });
  },

  // 关于弹窗，说明隐私开关存在服务器、换设备登录同样生效。
  showAbout() {
    wx.showModal({
      title: '校园食堂营养助手',
      content: '记录每一餐，吃得明白也吃得轻松。隐私开关保存在服务器，换设备登录同样生效。',
      showCancel: false,
      confirmText: '知道了',
      confirmColor: '#1D5838'
    });
  }
});
