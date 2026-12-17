const theme = require('../功能实现/主题.js');
const haptic = require('../功能实现/轻震动.js');

const THEME_MARKS = {
  forest: '🌲',
  cloud: '☁',
  dusk: '🌅',
  dark: '✦',
  minimal: '▫',
  custom: '📷'
};

const PAGES = [
  { route: '页面/营养首页/营养首页', url: '/页面/营养首页/营养首页', text: '首页', icon: '首页', tabKey: 'home' },
  { route: '页面/食堂菜单/食堂菜单', url: '/页面/食堂菜单/食堂菜单', text: '菜单', icon: '菜单', tabKey: 'menu' },
  { route: '页面/营养社区/营养社区', url: '/页面/营养社区/营养社区', text: '社区', icon: '社区', tabKey: 'community' },
  { route: '页面/消息中心/消息中心', url: '/页面/消息中心/消息中心', text: '消息', icon: '消息', tabKey: 'message' },
  { route: '页面/健康档案/健康档案', url: '/页面/健康档案/健康档案', text: '我的', icon: '我的', tabKey: 'mine' }
];

// 计算屏幕底部安全区高度（刘海屏的 Home 指示条），拿不到时按 12px 兜底，保证自定义底栏不被 Home 条压住。
function safeAreaBottom() {
  try {
    const info = wx.getWindowInfo ? wx.getWindowInfo() : wx.getSystemInfoSync();
    const inset = Number(info.safeAreaInsets && info.safeAreaInsets.bottom) || 0;
    const safe = info.safeArea;
    const fallback = safe && info.screenHeight
      ? Math.max(0, info.screenHeight - safe.bottom)
      : 0;
    return Math.max(inset, fallback, 12);
  } catch (e) {
    return 12;
  }
}

Component({
  data: {
    selected: 0,
    bump: -1,
    themeKey: 'forest',
    themeClass: 'theme-forest',
    themeMark: '🌲',
    tabStyle: 'orbit',
    hidden: false,
    safeBottom: 0,
    items: PAGES.map(p => ({ ...p, iconPath: '/' + '素材/导航栏' + '/' + p.icon + '.png', activeIconPath: '/' + '素材/导航栏' + '/' + p.icon + '-选中.png' }))
  },

  lifetimes: {
    // 组件挂载：先算安全区，再同步主题皮肤和当前选中项，首次渲染就显示正确的图标和选中态。
    attached() {
      this.setData({ safeBottom: safeAreaBottom() });
      this.syncTheme();
      this.syncRoute();
    }
  },

  methods: {
    // 按当前主题切换底栏图标目录（浅色 / 云海 / 暮光 / 深色）、右上角主题标记和 3D 样式（orbit 等），主题一换底栏图标跟着换色。
    syncTheme() {
      const state = theme.cachedState() || theme.stateOf('forest');
      const TAB_DIRS = {
        forest: '素材/导航栏/浅色',
        minimal: '素材/导航栏/浅色',
        custom: '素材/导航栏/浅色',
        cloud: '素材/导航栏/云海',
        dusk: '素材/导航栏/暮光',
        dark: '素材/导航栏/深色'
      };
      const dir = TAB_DIRS[state.key] || (state.tab && state.tab.dir) || '素材/导航栏/浅色';
      const items = PAGES.map(p => ({
        ...p,
        iconPath: '/' + dir + '/' + p.icon + '.png',
        activeIconPath: '/' + dir + '/' + p.icon + '-选中.png'
      }));
      let tabStyle = 'orbit';
      try { tabStyle = wx.getStorageSync('widgetStyle') || 'orbit'; } catch (e) {}
      this.setData({
        themeKey: state.key,
        themeClass: state.className || ('theme-' + state.key),
        themeMark: THEME_MARKS[state.key] || '🌲',
        tabStyle,
        items
      });
    },

    // 按当前页面路由反查该高亮第几个 Tab；app.js 包装过的 Page 在每次 onShow 时会调它，所以切 Tab、返回页面选中态都不会错。
    syncRoute(route) {
      const current = route || (getCurrentPages().slice(-1)[0] || {}).route || '';
      const index = PAGES.findIndex(p => p.route === current);
      if (index >= 0 && index !== this.data.selected) this.setData({ selected: index });
      this.syncTheme();
    },

    // 点击底栏：同一 Tab 只播一次弹跳动画不重新加载；切换 Tab 先播动画再 switchTab，并触发轻震动反馈。
    onTap(e) {
      const index = Number(e.currentTarget.dataset.index);
      if (!Number.isFinite(index) || index < 0 || index >= PAGES.length) return;
      haptic.light();
      if (index === this.data.selected) {
        this.setData({ bump: index });
        setTimeout(() => this.setData({ bump: -1 }), 260);
        return;
      }
      this.setData({ selected: index, bump: index });
      setTimeout(() => this.setData({ bump: -1 }), 320);
      wx.switchTab({ url: PAGES[index].url });
    }
  }
});
