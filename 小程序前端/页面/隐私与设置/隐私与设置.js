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

  onLoad() {
    wx.setNavigationBarTitle({ title: '隐私与设置' });
    this.loadSettings();
    this.loadVisitors();
    this.readCache();
    this.loadSecurity();
    this.loadNotification();
  },

  onUnload() {
    if (this.saveTimer) clearTimeout(this.saveTimer);
    if (this.visitorTimer) clearTimeout(this.visitorTimer);
  },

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

  pulseVisitor() {
    if (this.visitorTimer) clearTimeout(this.visitorTimer);
    this.setData({ visitorFlash: false });
    setTimeout(() => {
      this.setData({ visitorFlash: true });
      this.visitorTimer = setTimeout(() => this.setData({ visitorFlash: false }), 720);
    }, 50);
  },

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

  readCache() {
    try {
      const info = wx.getStorageInfoSync();
      const kb = Number(info.currentSize) || 0;
      this.setData({ cacheText: kb >= 1024 ? (kb / 1024).toFixed(1) + ' MB' : kb + ' KB' });
    } catch (e) {
      this.setData({ cacheText: '—' });
    }
  },

  noop() {},

  onInput(e) {
    const field = e.currentTarget.dataset.field;
    if (field) this.setData({ [field]: e.detail.value });
  },

  loadSecurity() {
    api.getWechatBindings().then(res => {
      const data = (res && res.data) || res || {};
      this.setData({ security: { username: data.username || '', hasWechat: !!data.hasWechat } });
    }).catch(() => {});
  },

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

  openPwdModal() {
    this.setData({ showPwdModal: true, oldPwd: '', newPwd: '', confirmPwd: '' });
  },

  closePwdModal() {
    this.setData({ showPwdModal: false });
  },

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

  打开主题装扮() {
    haptic.light();
    wx.navigateTo({ url: '/页面/主页装扮/主页装扮' });
  },

  openAgreement() {
    haptic.light();
    wx.navigateTo({ url: '/页面/隐私政策/隐私政策' });
  },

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
