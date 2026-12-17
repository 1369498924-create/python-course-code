const api = require('../../接口/接口请求.js');
const haptic = require('../../功能实现/轻震动.js');
const app = getApp();

Page({
  data: {
    username: '',
    password: '',
    isRegister: false,
    confirmPassword: '',
    submitting: false,
    agreed: false,
    wechatEnabled: false,
    forgotMode: false,
    forgotUsername: '',
    forgotCode: '',
    newPassword: '',
    debugCode: ''
  },

  onLoad() {
    this.setData({ agreed: !!wx.getStorageSync('privacyAgreed') });
    api.getWechatStatus().then(res => {
      this.setData({ wechatEnabled: !!(res && res.enabled) });
    }).catch(() => {});
  },

  onInput(e) {
    const field = e.currentTarget.dataset.field;
    this.setData({ [field]: e.detail.value });
  },

  toggleMode() {
    this.setData({ isRegister: !this.data.isRegister, forgotMode: false });
  },

  toggleAgree() {
    const agreed = !this.data.agreed;
    this.setData({ agreed });
    if (agreed) wx.setStorageSync('privacyAgreed', true);
    else wx.removeStorageSync('privacyAgreed');
  },

  openPrivacy() {
    wx.navigateTo({ url: '/页面/隐私政策/隐私政策' });
  },

  requireAgreement() {
    if (this.data.agreed) return true;
    wx.showToast({ title: '请先阅读并同意隐私说明', icon: 'none' });
    return false;
  },

  submit() {
    if (this.data.submitting || !this.requireAgreement()) return;
    const { username, password, confirmPassword, isRegister } = this.data;
    if (!username || !password) {
      wx.showToast({ title: '请输入账号密码', icon: 'none' });
      return;
    }
    if (isRegister && password !== confirmPassword) {
      wx.showToast({ title: '两次密码不一致', icon: 'none' });
      return;
    }

    this.setData({ submitting: true });
    const req = isRegister ? api.register({ username, password }) : api.login({ username, password });
    req.then(res => this.登录成功(res)).catch(err => {
      this.setData({ submitting: false });
      wx.showToast({ title: (err && err.message) || (isRegister ? '注册失败' : '登录失败'), icon: 'none' });
    });
  },

  登录成功(res) {
    const token = res.token || (res.data && res.data.token);
    const userInfo = res.user || (res.data && res.data.user);
    if (token) {
      wx.setStorageSync('token', token);
      wx.setStorageSync('userInfo', userInfo);
      app.globalData.token = token;
      app.globalData.userInfo = userInfo;
      haptic.success();
      wx.reLaunch({ url: '/页面/营养首页/营养首页' });
    } else {
      this.setData({ submitting: false });
      wx.showToast({ title: '登录返回异常，请重试', icon: 'none' });
    }
  },

  wechatLogin() {
    if (!this.requireAgreement()) return;
    if (!this.data.wechatEnabled) {
      wx.showModal({
        title: '微信登录暂未启用',
        content: '后端还没有配置小程序 AppID 和 Secret。请先在微信公众平台获取并填入 .env，再使用微信一键登录；现在可以先用账号密码登录。',
        showCancel: false
      });
      return;
    }
    this.setData({ submitting: true });
    wx.login({
      success: login => {
        if (!login.code) {
          this.setData({ submitting: false });
          wx.showToast({ title: '微信授权失败，请重试', icon: 'none' });
          return;
        }
        api.wechatLogin({ code: login.code }).then(res => this.登录成功(res)).catch(err => {
          this.setData({ submitting: false });
          wx.showModal({
            title: '微信登录失败',
            content: (err && err.message) || '请稍后重试，或先用账号密码登录',
            showCancel: false
          });
        });
      },
      fail: () => {
        this.setData({ submitting: false });
        wx.showToast({ title: '微信授权失败', icon: 'none' });
      }
    });
  },

  startForgot() {
    this.setData({ forgotMode: true, isRegister: false, forgotUsername: this.data.username });
  },

  backToLogin() {
    this.setData({ forgotMode: false, debugCode: '' });
  },

  sendCode() {
    const username = (this.data.forgotUsername || '').trim();
    if (!username) {
      wx.showToast({ title: '请输入账号', icon: 'none' });
      return;
    }
    api.forgotPassword(username).then(res => {
      const code = res.debugCode || (res.data && res.data.debugCode) || '';
      this.setData({ debugCode: code, forgotCode: code || this.data.forgotCode });
      wx.showModal({
        title: '验证码已生成',
        content: code ? ('当前是开发环境，验证码：' + code + '（10 分钟内有效）') : '如果账号存在，验证码会通过已绑定渠道发送。',
        showCancel: false
      });
    }).catch(err => {
      wx.showToast({ title: (err && err.message) || '获取验证码失败', icon: 'none' });
    });
  },

  resetPassword() {
    const { forgotUsername, forgotCode, newPassword } = this.data;
    if (!forgotUsername || !forgotCode || !newPassword) {
      wx.showToast({ title: '账号、验证码、新密码都要填', icon: 'none' });
      return;
    }
    if (newPassword.length < 6) {
      wx.showToast({ title: '新密码至少 6 位', icon: 'none' });
      return;
    }
    this.setData({ submitting: true });
    api.resetPassword({ username: forgotUsername, code: forgotCode, newPassword }).then(() => {
      this.setData({ submitting: false, forgotMode: false, password: '', confirmPassword: '' });
      wx.showModal({ title: '密码已重置', content: '请用新密码登录。', showCancel: false });
    }).catch(err => {
      this.setData({ submitting: false });
      wx.showToast({ title: (err && err.message) || '重置失败', icon: 'none' });
    });
  }
});
