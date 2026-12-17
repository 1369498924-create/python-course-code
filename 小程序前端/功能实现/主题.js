// 主页装扮：主题与图标映射。系统主题会换图标，自定义照片只换壁纸。
const PRESETS = {
  forest: {
    key: 'forest',
    name: '松林晨雾',
    kicker: 'FOREST MIST',
    desc: '纸感奶油底与深林绿，安静、耐看',
    background: '',
    quickBase: '/素材/快捷',
    bowl: '/素材/品牌/碗形标志.png',
    navColor: '#123C29',
    pageBg: '#F4F6EF',
    tab: {
      color: '#8B978D',
      selectedColor: '#1D5838',
      backgroundColor: '#FCFBF7',
      dir: '素材/导航栏/浅色'
    }
  },
  minimal: {
    key: 'minimal',
    name: '最简留白',
    kicker: 'MINIMAL PAPER',
    desc: '去掉背景图和装饰光斑，只留干净纸面',
    background: '',
    quickBase: '/素材/快捷',
    bowl: '/素材/品牌/碗形标志.png',
    navColor: '#FAFAF6',
    navFront: '#000000',
    pageBg: '#F2F2ED',
    tab: {
      color: '#7F8C85',
      selectedColor: '#234437',
      backgroundColor: '#FAFAF6',
      dir: '素材/导航栏/浅色'
    }
  },
  dark: {
    key: 'dark',
    name: '深色静谧',
    kicker: 'MIDNIGHT CALM',
    desc: '墨绿深夜壁纸，内容卡片保持明亮可读',
    background: '',
    quickBase: '/素材/快捷',
    bowl: '/素材/品牌/碗形标志.png',
    navColor: '#0B1512',
    pageBg: '#0C1512',
    tab: {
      color: '#8FA39A',
      selectedColor: '#F4D58A',
      backgroundColor: '#0B1512',
      dir: '素材/导航栏/深色'
    }
  },
  cloud: {
    key: 'cloud',
    name: '云海晴空',
    kicker: 'MORNING CLOUD',
    desc: '蓝调天空与薄云，图标同步变成雾蓝',
    background: '/素材/主题/云海.jpg',
    quickBase: '/素材/快捷/云海',
    bowl: '/素材/品牌/云海/碗形标志.png',
    navColor: '#255273',
    pageBg: '#E9F1F7',
    tab: {
      color: '#7D8FA2',
      selectedColor: '#245C8C',
      backgroundColor: '#F7FAFD',
      dir: '素材/导航栏/云海'
    }
  },
  dusk: {
    key: 'dusk',
    name: '暮光琥珀',
    kicker: 'AMBER DUSK',
    desc: '暖棕落日与琥珀光，图标同步变成焦糖',
    background: '/素材/主题/暮光.jpg',
    quickBase: '/素材/快捷/暮光',
    bowl: '/素材/品牌/暮光/碗形标志.png',
    navColor: '#5A3A28',
    pageBg: '#F3EADF',
    tab: {
      color: '#9B8A7D',
      selectedColor: '#7B4A31',
      backgroundColor: '#FDF8F1',
      dir: '素材/导航栏/暮光'
    }
  },
  custom: {
    key: 'custom',
    name: '自定义壁纸',
    kicker: 'MY OWN SCENE',
    desc: '只把壁纸换成你的照片，按钮与图标保持默认',
    background: '',
    quickBase: '/素材/快捷',
    bowl: '/素材/品牌/碗形标志.png',
    navColor: '#123C29',
    pageBg: '#F4F6EF',
    tab: {
      color: '#8B978D',
      selectedColor: '#1D5838',
      backgroundColor: '#FCFBF7',
      dir: '素材/导航栏/浅色'
    }
  }
};

const TAB_ICONS = ['首页', '菜单', '社区', '消息', '我的'];

function fullUrl(path) {
  if (!path) return '';
  if (/^https?:\/\//.test(path) || /^data:/.test(path)) return path;
  const app = getApp();
  const base = (app && app.globalData && app.globalData.baseUrl) || '';
  // baseUrl 末尾是 /api，静态资源要回到站点根目录
  return base.replace(/\/api\/?$/, '') + path;
}

function stateOf(theme, imageUrl, imageData) {
  const key = theme === 'custom' || PRESETS[theme] ? theme : 'forest';
  const preset = PRESETS[key];
  const custom = key === 'custom';
  return {
    key,
    name: custom ? '自定义壁纸' : preset.name,
    kicker: preset.kicker,
    desc: preset.desc,
    className: 'theme-' + key,
    background: custom ? (imageData || fullUrl(imageUrl)) : preset.background,
    imageUrl: custom ? (imageUrl || '') : '',
    imageData: custom ? (imageData || '') : '',
    quickBase: preset.quickBase,
    bowl: preset.bowl,
    navColor: preset.navColor,
    navFront: preset.navFront || '#ffffff',
    pageBg: preset.pageBg || '#F4F6EF',
    tab: preset.tab,
    hasCustomPhoto: custom
  };
}

function applyNavigationBar(state) {
  if (!state) return;
  wx.setNavigationBarColor({
    frontColor: state.navFront || '#ffffff',
    backgroundColor: state.navColor,
    animation: { duration: 300, timingFunc: 'easeIn' }
  });
}

function applyPageBackground(state) {
  if (!state || !wx.setBackgroundColor) return;
  wx.setBackgroundColor({
    backgroundColor: state.pageBg || '#F4F6EF',
    backgroundColorTop: state.pageBg || '#F4F6EF',
    backgroundColorBottom: state.pageBg || '#F4F6EF'
  });
}

function applyTabBar(state) {
  if (!state || !state.tab) return;
  // 自定义 TabBar 已接管底部导航；此时再调原生 setTabBarStyle/Item 会和自定义组件冲突
  try {
    const app = getApp();
    if (app && app.globalData && app.globalData.customTabBar) return;
  } catch (e) {}
  const tab = state.tab;
  wx.setTabBarStyle({
    color: tab.color,
    selectedColor: tab.selectedColor,
    backgroundColor: tab.backgroundColor,
    borderStyle: 'white'
  });
  TAB_ICONS.forEach((name, index) => {
    wx.setTabBarItem({
      index,
      iconPath: tab.dir + '/' + name + '.png',
      selectedIconPath: tab.dir + '/' + name + '-选中.png'
    });
  });
}

function resetTabBar() {
  applyTabBar(stateOf('forest', ''));
}

function applyHomeChrome(state) {
  applyNavigationBar(state);
  applyTabBar(state);
  applyPageBackground(state);
}

function cacheState(state) {
  if (!state) return;
  try {
    wx.setStorageSync('homeThemeState', {
      theme: state.key,
      imageUrl: state.imageUrl || '',
      imageData: state.imageData || '',
      name: state.name
    });
  } catch (e) {}
}

function cachedState() {
  try {
    const cached = wx.getStorageSync('homeThemeState');
    if (!cached || !cached.theme) return null;
    return stateOf(cached.theme, cached.imageUrl || '', cached.imageData || '');
  } catch (e) {
    return null;
  }
}

module.exports = {
  PRESETS,
  stateOf,
  fullUrl,
  applyNavigationBar,
  applyTabBar,
  resetTabBar,
  applyHomeChrome,
  cacheState,
  cachedState
};
