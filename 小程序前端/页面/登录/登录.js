// 【模块职责】职责：账号密码登录、注册、找回密码、微信一键登录的统一入口，并把登录态写进本地缓存和 globalData。
// 上游：未登录时被各页拦截后跳转；注销账号、退出登录后 reLaunch 到这里。
// 下游：login / register / forgotPassword / resetPassword / wechatLogin / getWechatStatus；隐私政策页校对同意状态。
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

  // 恢复上次是否已同意隐私说明，并查一次后端微信登录是否可用（决定微信按钮能否点）。
  onLoad() {
    this.setData({ agreed: !!wx.getStorageSync('privacyAgreed') });
    api.getWechatStatus().then(res => {
      this.setData({ wechatEnabled: !!(res && res.enabled) });
    }).catch(() => {});
  },

  // 输入框通用处理：按 data-field 把值写回对应字段。
  onInput(e) {
    const field = e.currentTarget.dataset.field;
    this.setData({ [field]: e.detail.value });
  },

  // 在登录和注册之间切换，切过去时顺手关掉找回密码面板。
  toggleMode() {
    this.setData({ isRegister: !this.data.isRegister, forgotMode: false });
  },

  // 勾选或取消隐私同意，同意状态落本地缓存，下次进页面自动勾上。
  toggleAgree() {
    const agreed = !this.data.agreed;
    this.setData({ agreed });
    if (agreed) wx.setStorageSync('privacyAgreed', true);
    else wx.removeStorageSync('privacyAgreed');
  },

  // 打开隐私政策页。
  openPrivacy() {
    wx.navigateTo({ url: '/页面/隐私政策/隐私政策' });
  },

  // 统一前置校验：没同意隐私就先提示并拦住后续操作，注册、登录、微信登录都要过这一关。
  requireAgreement() {
    if (this.data.agreed) return true;
    wx.showToast({ title: '请先阅读并同意隐私说明', icon: 'none' });
    return false;
  },

  // 账号密码提交：先校验同意隐私、账号密码非空、注册时两次密码一致，再按当前模式调登录或注册接口；失败把后端中文提示直接 toast。
  // 方法：校验链：同意隐私 → 账号密码非空 → 注册时两次密码一致 → 再按模式调登录或注册，后端中文提示直接 toast。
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

  // 登录/注册/微信登录成功后的统一收尾：token 和用户信息写本地缓存与 globalData，给一次成功震动，reLaunch 到首页（清掉页面栈避免返回登录页）。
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

  // 微信一键登录：先校验隐私同意和微信是否可用（不可用时弹窗说明要配 AppID/Secret），再 wx.login 拿 code 换后端登录态。
  // 方法：一键登录：先查后端微信配置是否可用，再 wx.login 拿 code 换登录态，避免按钮点了没反应。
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

  // 切到找回密码面板，并把已输入的账号名带过去省一次输入。
  startForgot() {
    this.setData({ forgotMode: true, isRegister: false, forgotUsername: this.data.username });
  },

  // 退出找回密码面板并清掉验证码回显。
  backToLogin() {
    this.setData({ forgotMode: false, debugCode: '' });
  },

  // 申请验证码：开发环境后端会把验证码直接返回，这里弹窗显示并自动填好；生产环境只提示已发送。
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

  // 提交重置：账号、验证码、新密码都要填，新密码至少 6 位，成功后回登录态并清空密码框。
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
