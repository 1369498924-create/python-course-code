const theme = require('./功能实现/主题.js');

// 让所有页面在 onShow 时自动恢复当前壁纸主题的导航栏、TabBar 和页面背景。
// 否则深色/最简主题切到其他 Tab 后，导航栏会退回页面默认色。
if (typeof Page === 'function' && !Page.__主题已包装) {
  const 原始Page = Page;
  const 包装Page = function (options) {
    if (!options || typeof options !== 'object') return 原始Page(options);
    const 原始OnShow = options.onShow;
    options.onShow = function () {
      const state = theme.cachedState();
      if (state) theme.applyHomeChrome(state);
      // 自定义 TabBar 不会自动知道当前页，这里在每次进页时同步选中态和主题皮肤
      try {
        if (typeof this.getTabBar === 'function') {
          const bar = this.getTabBar();
          if (bar && typeof bar.syncRoute === 'function') bar.syncRoute(this.route);
        }
      } catch (e) {}
      if (typeof 原始OnShow === 'function') return 原始OnShow.call(this);
    };
    return 原始Page(options);
  };
  包装Page.__主题已包装 = true;
  Page = 包装Page;
}

App({
  globalData: {
    userInfo: null,
    token: '',
    // 底部导航改由 custom-tab-bar 渲染，主题切换不再调用原生 setTabBarItem
    customTabBar: true,
    // 接入层（Flask 骨架，8080）统一对外；8080 不通时自动回退到模型服务 8000
    baseUrl: 'https://673883fd.r24.cpolar.top/api',
    // 公网地址由 cpolar 隧道提供，重启客户端后会变，需要在 探测后端地址 里同步
    openid: ''
  },

  onLaunch() {
    this.隐藏原生底栏();
    // 检查本地登录态
    const token = wx.getStorageSync('token');
    const userInfo = wx.getStorageSync('userInfo');
    if (token) {
      this.globalData.token = token;
      this.globalData.userInfo = userInfo;
    }
    this.globalData.apiReady = this.探测后端地址();
  },

  onShow() {
    this.隐藏原生底栏();
    // 主题在任意 tab 回来都能恢复，不用先回首页
    setTimeout(() => {
      const state = theme.cachedState();
      if (state) theme.applyHomeChrome(state);
    }, 120);
  },

  // 部分开发者工具版本在 custom=true 时仍会保留原生底栏，主动隐藏一次，避免和自定义 3D 底栏叠成两层
  隐藏原生底栏() {
    try {
      wx.hideTabBar({ animation: false, fail() {} });
    } catch (e) {}
  },

  // 模拟器、手机同一 WiFi、手机热点三种地址都试一遍，谁先通就用谁
  // 先探 Flask 接入层（8080），全都不通再探模型服务（8000），保证接入层没起也不会白屏
  探测后端地址() {
    const 自定义 = wx.getStorageSync('apiBaseUrl') || '';
    const 接入层 = [
      自定义,
      'https://673883fd.r24.cpolar.top/api',
      'http://172.20.10.3:8080/api',
      'http://10.153.182.122:8080/api',
      'http://127.0.0.1:8080/api'
    ].filter((item, index, list) => item && list.indexOf(item) === index);
    const 直连 = [
      'http://172.20.10.3:8000/api',
      'http://10.153.182.122:8000/api',
      'http://127.0.0.1:8000/api'
    ];

    const 探测一个 = base => new Promise(resolve => {
      wx.request({
        url: base + '/health',
        method: 'GET',
        timeout: 3000,
        success: res => resolve(res.statusCode === 200 ? base : ''),
        fail: () => resolve('')
      });
    });

    const 探一轮 = list => new Promise(resolve => {
      let 已结束 = false;
      let 待返回 = list.length;
      if (!待返回) {
        resolve('');
        return;
      }
      const 结束 = base => {
        if (已结束) return;
        已结束 = true;
        resolve(base || '');
      };
      list.forEach(base => {
        探测一个(base).then(hit => {
          if (hit) {
            结束(hit);
            return;
          }
          待返回 -= 1;
          if (待返回 === 0) 结束('');
        });
      });
      // 极端情况下某个探测一直不回调，也不能卡住首页
      setTimeout(() => 结束(''), 4000);
    });

    return 探一轮(接入层).then(hit => {
      if (hit) {
        this.globalData.baseUrl = hit;
        return hit;
      }
      return 探一轮(直连).then(second => {
        if (second) this.globalData.baseUrl = second;
        return this.globalData.baseUrl;
      });
    });
  }
});

