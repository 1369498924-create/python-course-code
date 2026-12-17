// 【模块职责】职责：小程序主入口，一屏汇总“今天”的日期天气、今日营养进度、三餐快捷操作、今日饮水、打卡徽章、当季推荐与快捷功能入口。
// 上游：小程序启动默认页、底部导航第 1 个 Tab；各功能页完成后 switchTab 回到这里看结果。
// 下游：接口/接口请求.js（getDailyStats、getWeeklyStats、getWarmMessage、getCurrentWeather、getSeasonalRecommendations、getCheckinSummary、getCompensationPrompt 等）；功能实现/主题.js 管皮肤，功能组件/营养小提示 管文案轮换；写库通过 createMeal 落到用餐记录表。
const api = require('../../接口/接口请求.js');
const util = require('../../功能实现/工具.js');
const haptic = require('../../功能实现/轻震动.js');
const theme = require('../../功能实现/主题.js');
const 菜品缩略图 = require('../../功能实现/菜品缩略图.js');
// 独立功能模块：营养小提示（文案、5 秒轮换、展开收起全在模块内）
const 营养小提示 = require('../../功能实现/功能组件/营养小提示/营养小提示.js');

// 快捷图标统一“轻触 + 进页面”，让手指按下时有明确回应
function 轻触跳转(url) {
  haptic.light();
  wx.navigateTo({ url });
}

// 后端菜品图是 /food_images/... 相对地址，补成当前后端主机
function 图片全地址(url) {
  if (!url) return '';
  if (/^(http|https|wxfile|file|data):/i.test(url)) return url;
  const 根 = String((getApp().globalData.baseUrl || '')).replace(/\/api\/?$/, '');
  if (!根) return url;
  return 根 + (url.charAt(0) === '/' ? url : '/' + url);
}

// 营养素展示配置：key 对应后端 intake / targets 里的字段
const NUTRIENT_DEFS = [
  { key: 'protein',  label: '蛋白质',    unit: 'g',  color: '#ef6c00' },
  { key: 'carbs',    label: '碳水化合物', unit: 'g',  color: '#1565c0' },
  { key: 'fat',      label: '脂肪',      unit: 'g',  color: '#c62828' },
  { key: 'fiber',    label: '膳食纤维',  unit: 'g',  color: '#2e7d32' },
  { key: 'vitaminA', label: '维生素 A',  unit: 'μg', color: '#f9a825' },
  { key: 'vitaminC', label: '维生素 C',  unit: 'mg', color: '#ad1457' },
  { key: 'calcium',  label: '钙',        unit: 'mg', color: '#00838f' },
  { key: 'iron',     label: '铁',        unit: 'mg', color: '#6a1b9a' },
  { key: 'sodium',   label: '钠',        unit: 'mg', color: '#546e7a', limit: true }
];

const 星期文案 = ['星期日', '星期一', '星期二', '星期三', '星期四', '星期五', '星期六'];
const 雨滴 = Array.from({ length: 12 }, (_, i) => ({
  id: i,
  left: 3 + ((i * 37) % 94),
  delay: -(i * 0.13).toFixed(2),
  duration: (1.05 + (i % 4) * 0.14).toFixed(2)
}));
const 雪花 = Array.from({ length: 14 }, (_, i) => ({
  id: i,
  left: 4 + ((i * 29) % 92),
  delay: -(i * 0.36).toFixed(2),
  duration: (4.6 + (i % 4) * 0.55).toFixed(2),
  size: 12 + (i % 4) * 3
}));

const 季节句子 = {
  spring: [
    '春天适合把日子过得轻一点，绿叶菜和春笋都在等你。',
    '风开始变软了，多吃一口新鲜的颜色，心情也会亮起来。',
    '春天不必赶路，慢慢吃完一顿饭，就是很好的开始。',
    '换季的时候肠胃最怕折腾，今天吃点温和的，比硬撑更舒服。',
    '春雨一落，食堂的青菜格外水灵，记得给自己加一份绿的。',
    '早上还有点凉，中午就暖了，外套和胃口都别收得太快。',
    '春天容易犯困，午饭别只吃面，配点蛋白质会更有精神。',
    '花开的时候也别忘了吃饭，季节限定的好心情要配一顿热饭。',
    '春笋、豌豆和香椿都上市了，尝鲜可以，主食和蛋白质也别落下。',
    '风大的日子容易口干，课间喝几口温水，比一杯甜饮更舒服。',
    '春天适合把重口味收一收，清蒸、白灼和凉拌也能吃得有滋味。',
    '下午犯困不一定是没睡够，午饭吃得太撑也会让脑子发沉。'
  ],
  summer: [
    '天热的时候，别用冰饮糊弄自己，慢慢吃，身体会舒服很多。',
    '夏天的胃口怕油腻，清爽一点，反而更有力气。',
    '日头很长，记得给自己留一顿不慌不忙的饭。',
    '出汗多的时候，水和一点点盐分都要补，别只靠冰奶茶。',
    '食堂的凉菜很诱人，但荤素搭配好，下午才不会饿得发慌。',
    '夏天吃饭别贪快，烫嘴的热汤放一放，肠胃会谢谢你。',
    '空调房里坐久了，来一碗热汤出点汗，比一直吹冷风舒服。',
    '晚风起来再去吃饭，避开最晒的那一阵，胃口也会好一点。',
    '冰饮喝着痛快，但别空腹灌；先吃点主食，胃会安稳很多。',
    '夏天蛋白质消耗快，鸡蛋、豆腐和瘦肉轮着吃，别只啃西瓜。',
    '凉拌菜爽口，酱料却容易藏盐，少浇一点，味道也够。',
    '中午最热的时候别急着跑，等日头偏西再出门更舒服。'
  ],
  autumn: [
    '秋燥的时候，一碗热汤比奶茶更懂你。',
    '天气开始收凉，南瓜、莲藕和热粥都正当时。',
    '秋天适合把脚步放慢，好好吃饭，好好照顾自己。',
    '早晚温差大，出门带件外套，别让一顿热饭白吃。',
    '秋天容易口干，水果和温水比含糖饮料更解渴。',
    '贴秋膘不是多吃油，而是把蛋白质和主食吃够。',
    '落叶的时候也别忘了吃早饭，空着肚子上课会更冷。',
    '秋天的新米很香，配一份深色蔬菜，简单又踏实。',
    '柿子、石榴和板栗都好吃，但别拿它们当正餐，蛋白质也要有。',
    '秋雨过后降温快，晚饭吃点热的，回宿舍路上不容易受凉。',
    '天气干的时候，嘴唇和皮肤先有感觉，水和水果都别省。',
    '秋天适合把宵夜换成热牛奶或一小碗粥，睡得会更踏实。'
  ],
  winter: [
    '天冷了，先把手心捂热，再去排队打饭。',
    '冬天先把胃暖起来，热汤和米饭会替你把风挡住。',
    '再忙也要吃口热的，身体暖和了，日子就不难。',
    '穿得再厚，空着肚子也会冷，早饭吃热的最管用。',
    '冬天别用一顿火锅抵三顿，规律吃饭比暴食更扛冻。',
    '天黑得早，晚饭别拖太晚，吃完还能慢慢走回宿舍。',
    '手脚冰凉的时候，先喝口热汤，再谈别的。',
    '冬天蔬果吃得少，记得加一份水果，别只靠肉和面。',
    '早上赖床也别把早饭省掉，一个鸡蛋加一杯热饮就能顶住。',
    '火锅、烤肉偶尔吃一次没关系，第二天清淡一点，胃会缓过来。',
    '冬天喝水不容易觉得渴，但暖气房里更需要小口补水。',
    '天黑路滑，晚饭别拖到太晚，吃完慢慢走回去就好。'
  ]
};

// 天气/温度对应的第二句也有多个版本，按日期和小时轮换，避免每天同一句
const 天气句子 = {
  rain: [
    '外面有雨，路上慢一点，回来先喝口热的。',
    '雨天排队的人多，带把伞，也别为了赶时间吃太快。',
    '地面湿滑，鞋子选防滑的，回来喝碗热汤暖暖胃。',
    '雨声适合慢慢吃饭，别把午饭又拖成下午茶。'
  ],
  snow: [
    '下雪了，走路别急，热汤会让今天暖起来。',
    '雪天路滑，手套戴好，回食堂先吃点热的。',
    '化雪的时候最冷，别只顾拍照，先把胃照顾好。',
    '雪天适合一碗热粥，慢慢吃，别让手冻僵了。'
  ],
  cold: [
    '今天有点冷，外套穿好，别在风里硬扛。',
    '降温了，早饭吃点热的，上午上课才坐得住。',
    '风大的时候别省那件外套，吃完饭走快两步就暖了。',
    '天冷别空着肚子出门，一杯热水也算照顾自己。'
  ],
  hot: [
    '今天很热，少油少冰，记得多给自己补点水。',
    '太阳很晒，饭后别急着在外面走，找阴凉处歇一会儿。',
    '热天容易没胃口，清淡不等于只吃水果，蛋白质也要有。',
    '出汗多，水要小口多次喝，别等渴了才想起来。'
  ],
  gray: [
    '天色有点灰，走慢一点，回食堂喝碗热粥。',
    '雾蒙蒙的天，口罩戴好，别在路边久站。',
    '空气不透亮的时候，少去尘土大的地方，吃饭前先洗手。',
    '天色暗一点没关系，食堂的灯和热饭都在。'
  ],
  night: [
    '夜里风凉，回去的路上慢一点，别空着肚子睡。',
    '这么晚了，别再点重油的外卖，热一点、少一点就好。',
    '夜宵可以有，但别让一顿夜宵顶掉明天的早饭。',
    '忙到这个点，先喝口水，再决定要不要加餐。'
  ],
  clear: [
    '阳光正好，吃完饭去操场走一圈吧。',
    '天气透亮，饭后散散步，比立刻躺回宿舍舒服。',
    '晴天适合把午饭吃完整，下午才有精神晒太阳。',
    '光好心情也好，记得按时吃饭，别只顾拍照。'
  ],
  default: [
    '天有点淡，但食堂的灯是暖的，坐下来好好吃。',
    '不冷不热的日子最适合规律吃饭，别随便对付。',
    '今天没什么特别，照顾好三餐就是最好的安排。',
    '胃口一般的时候，选一荤一素，简单也不会出错。'
  ]
};

// 从一组文案里按种子挑一句（种子来自日期/小时/偏移，保证同一天同一时段稳定）。
function 取句子(池, seed) {
  const list = 池 && 池.length ? 池 : 天气句子.default;
  return list[Math.abs(seed) % list.length];
}

// 按月份判断季节，并细分早春/暮春、初夏/盛夏、初秋/深秋等。
function 本地季节(month) {
  if (month >= 3 && month <= 5) {
    return { key: 'spring', name: month === 3 ? '早春' : (month >= 4 ? '暮春' : '春天'), emoji: '🌸' };
  }
  if (month >= 6 && month <= 8) {
    return { key: 'summer', name: month === 6 ? '初夏' : (month >= 7 ? '盛夏' : '夏天'), emoji: '🌿' };
  }
  if (month >= 9 && month <= 11) {
    return { key: 'autumn', name: month === 9 ? '初秋' : '深秋', emoji: '🍂' };
  }
  return { key: 'winter', name: month === 12 ? '初冬' : '深冬', emoji: '❄️' };
}

// 首屏先按本机时间把日期、季节、问候摆好，天气数据回来后再替换温度和场景
const 此刻 = new Date();
const 当前季节 = 本地季节(此刻.getMonth() + 1);
const 初始白天 = 此刻.getHours() >= 6 && 此刻.getHours() < 18;

// 按天气图标和昼夜决定天气舞台要显示哪些元素：太阳/月亮、云层、雨、雪、雾、闪电、星空。
function 生成场景(iconKey, isDay) {
  const icon = iconKey || 'partly';
  const 雨天 = ['rain', 'heavy-rain', 'drizzle', 'thunder', 'sleet'].indexOf(icon) >= 0;
  const 雪天 = ['snow', 'sleet'].indexOf(icon) >= 0;
  return {
    showSun: isDay && (icon === 'clear' || icon === 'partly'),
    showMoon: !isDay && (icon === 'clear' || icon === 'partly'),
    showCloud: icon !== 'clear',
    cloudMid: icon !== 'partly' && icon !== 'clear',
    showRain: 雨天,
    heavyRain: icon === 'heavy-rain' || icon === 'thunder',
    showSnow: 雪天,
    showFog: icon === 'fog' || icon === 'dust',
    showLightning: icon === 'thunder',
    showStars: !isDay && (icon === 'clear' || icon === 'partly' || icon === 'fog')
  };
}

// 按钟点生成问候语（深夜、早晨、上午、午间、下午、晚上）。
function 生成问候(hour) {
  if (hour < 5) return '夜深了，早点休息';
  if (hour < 9) return '早上好，慢慢开始今天';
  if (hour < 12) return '上午好，记得好好吃早饭';
  if (hour < 14) return '午安，慢慢吃，别赶';
  if (hour < 18) return '下午好，给自己一点松弛';
  if (hour < 23) return '晚上好，今天辛苦了';
  return '夜深了，别把自己熬太晚';
}

// 拼一句“季节句 + 天气句”：季节句按季节取，天气句按雨雪、温度、雾霾、昼夜、晴天挑选池子；种子带日期和小时，避免每天同一句。
// 方法：种子轮换法：日期×31 + 日×3 + 小时×11 + 分钟 + 偏移×7 算出种子，对文案池取模，保证同一时段稳定、隔天换句。
function 生成暖心话(seasonKey, iconKey, temperature, isDay, month, day, offset) {
  const lines = 季节句子[seasonKey] || 季节句子.autumn;
  const hour = new Date().getHours();
  const minute = new Date().getMinutes();
  const seed = month * 31 + day * 3 + hour * 11 + minute + (Number(offset) || 0) * 7;
  const first = lines[Math.abs(seed) % lines.length];
  let 池 = 天气句子.default;
  if (['rain', 'heavy-rain', 'drizzle', 'thunder'].indexOf(iconKey) >= 0) {
    池 = 天气句子.rain;
  } else if (iconKey === 'snow' || iconKey === 'sleet') {
    池 = 天气句子.snow;
  } else if (temperature !== null && Number(temperature) <= 12) {
    池 = 天气句子.cold;
  } else if (temperature !== null && Number(temperature) >= 30) {
    池 = 天气句子.hot;
  } else if (iconKey === 'fog' || iconKey === 'dust') {
    池 = 天气句子.gray;
  } else if (!isDay) {
    池 = 天气句子.night;
  } else if (iconKey === 'clear') {
    池 = 天气句子.clear;
  }
  const second = 取句子(池, seed + 3);
  return first + second;
}

const 初始场景 = 生成场景('unknown', 初始白天);


Page({
  data: {
    daily: null,
    weekly: [],
    caloriePercent: 0,
    nutrients: [],
    sodiumTip: '',
    // 今日营养摄入默认只露 3 项，点「展开全部营养」看完整 9 项
    nutritionExpanded: false,
    currentTip: null,
    tipExpanded: false,
    isLoading: true,
    // 昨天营养结余弹窗（第二天第一次打开时由后端告诉要不要弹）
    compensation: null,
    compensationChoice: true,
    compensationSubmitting: false,
    // 营养打卡：连续天数 + 最近徽章
    checkin: null,
    checkingIn: false,
    // 今日饮水：本地按天记录，8 杯 × 250ml
    waterCups: Array.from({ length: 8 }, (_, i) => ({ id: i, filled: false })),
    waterMl: 0,
    waterTarget: 2000,
    waterPercent: 0,
    waterDone: false,
    waterRecords: [],
    waterBottleOpen: false,
    waterBottleOptions: [
      { ml: 250, label: '水杯', note: '250ml', icon: '🥛' },
      { ml: 380, label: '小瓶装', note: '380ml', icon: '🍶' },
      { ml: 500, label: '农夫山泉', note: '500ml', icon: '💧' },
      { ml: 550, label: '大瓶装', note: '550ml', icon: '🧴' },
      { ml: 1000, label: '一升壶', note: '1000ml', icon: '🫙' }
    ],
    // 主页装扮：预设主题换整套图标，自定义照片只换壁纸
    homeTheme: 'forest',
    homeThemeName: '松林晨雾',
    homeThemeClass: 'theme-forest',
    widgetStyle: 'orbit',
    homeBg: '',
    homeBowl: '/素材/品牌/碗形标志.png',
    quickBase: '/素材/快捷',
    // 日期 / 天气 / 季节
    todayLabel: 此刻.getFullYear() + '年' + (此刻.getMonth() + 1) + '月' + 此刻.getDate() + '日',
    weekdayLabel: 星期文案[此刻.getDay()],
    greeting: 生成问候(此刻.getHours()),
    warmMessage: '今天也要好好吃饭',
    seasonKey: 当前季节.key,
    seasonName: 当前季节.name,
    seasonEmoji: 当前季节.emoji,
    weatherLoading: true,
    weatherLocationSource: '',
    weatherManual: false,
    weatherRegion: [],
    weatherRegionLabel: '',
    weather: {
      iconKey: 'unknown',
      condition: '天气感知中',
      emoji: '🛰️',
      temperature: '--',
      humidity: '',
      city: '重庆',
      isDay: 初始白天
    },
    weatherScene: 初始场景,
    rainDrops: 雨滴,
    snowFlakes: 雪花,
    seasonalTitle: '',
    seasonalAdvice: '',
    seasonalItems: [],
    seasonalPoolCount: 0,
    seasonOffset: 0,
    // 季节菜品详情弹层：点卡片直接看数据，不用跳菜单
    seasonSheetOpen: false,
    seasonMenuOpen: false,
    seasonDish: null,
    seasonAddedMeal: '',
    seasonFacts: [],
    seasonAdding: false
  },

  // 首次进入先用本地缓存的主题立刻上屏，避免白屏闪一下默认皮肤。
  onLoad() {
    const cached = theme.cachedState();
    if (cached) this.应用主题(cached);
    // 暖心话由后台按这次登录的时间生成，前端不再提供手动更换
  },

  // 首页的总刷新：暖心话、日期问候、天气与季节推荐、主题、组件花样、今日/本周数据、打卡、饮水、昨日补偿提示，并挂载营养小提示轮换。
  onShow() {
    this.loadWarmMessage();
    this.refreshToday();
    this.loadSeasonWeather();
    this.loadTheme();
    this.loadWidgetStyle();
    this.loadData();
    this.loadCheckin();
    this.loadWater();
    this.check补偿();
    营养小提示.挂载(this);
  },

  // 自定义主题时，用户可在“主页装扮”里选 4 套组件花样，首页卡片和底栏一起换
  loadWidgetStyle() {
    let style = 'orbit';
    try { style = wx.getStorageSync('widgetStyle') || 'orbit'; } catch (e) {}
    this.setData({ widgetStyle: style });
    const tabbar = this.getTabBar && this.getTabBar();
    if (tabbar) tabbar.syncTheme();
  },

  // 切走时恢复底部导航显示，并停掉营养小提示的定时轮换。
  onHide() {
    // 主题是用户主动选择的，切到其他 tab 也保留，不再重置底部导航
    const tabbar = this.getTabBar && this.getTabBar();
    if (tabbar) tabbar.setData({ hidden: false });
    营养小提示.停止(this);
  },

  // 页面卸载时停掉营养小提示轮换。
  onUnload() {
    营养小提示.停止(this);
  },

  // 点末尾的小三角：展开完整内容并暂停轮换；再点收起并恢复轮换
  toggleTip() {
    if (this.提示控制器) this.提示控制器.点三角();
  },

  // 今日营养摄入：收起只显示三大营养素，展开显示全部 9 项
  toggle营养() {
    this.setData({ nutritionExpanded: !this.data.nutritionExpanded });
  },

  // 下拉刷新：日期、天气（强制重取）、今日与本周数据，最后收起刷新动画。
  onPullDownRefresh() {
    this.refreshToday();
    this.loadSeasonWeather(true);
    this.loadData().then(() => wx.stopPullDownRefresh());
  },

  // 读取主页装扮；本地缓存先上屏，再以后端为准，换设备也能同步
  loadTheme() {
    const cached = theme.cachedState();
    if (cached) this.应用主题(cached);

    api.getHomeTheme().then(res => {
      const data = (res && res.data) ? res.data : (res || {});
      const state = theme.stateOf(data.theme, data.imageUrl, data.imageData);
      this.应用主题(state);
    }).catch(() => {
      // 网络失败不影响当前页面，保留缓存或默认森林主题
    });
  },

  // 应用一套主题：换首页图标集、壁纸、碗形标志、快捷图标底色，并同步导航栏和背景，同时写缓存。
  应用主题(state) {
    if (!state) return;
    this.setData({
      homeTheme: state.key,
      homeThemeName: state.name,
      homeThemeClass: state.className,
      homeBg: state.background || '',
      homeBowl: state.bowl,
      quickBase: state.quickBase
    });
    theme.applyHomeChrome(state);
    theme.cacheState(state);
  },

  // 进主页装扮页。
  打开主题() {
    haptic.light();
    wx.navigateTo({ url: '/页面/主页装扮/主页装扮' });
  },

  // 日期、星期和问候：进入小程序第一眼就看到今天
  refreshToday() {
    const d = new Date();
    const month = d.getMonth() + 1;
    const day = d.getDate();
    const season = 本地季节(month);
    this.setData({
      todayLabel: d.getFullYear() + '年' + month + '月' + day + '日',
      weekdayLabel: 星期文案[d.getDay()],
      greeting: 生成问候(d.getHours()),
      seasonKey: season.key,
      seasonName: season.name,
      seasonEmoji: season.emoji
    });
  },

  // 暖心话只从后台取：同一段登录时间里文案稳定，下次登录由后台自动换
  loadWarmMessage() {
    api.getWarmMessage().then(res => {
      const data = (res && res.data) || res || {};
      if (data.message) this.setData({ warmMessage: data.message });
    }).catch(() => {
      // 网络失败保留上一句，不在前端自己造一句
    });
  },

  // 天气：先读 30 分钟缓存，再定位；拒绝定位就按学校所在城市重庆取天气
  // 方法：三级取数：先复用进行中的请求（onLoad/onShow 会连点），再看 10 分钟内存缓存，最后看 30 分钟本地缓存——缓存还要核对地区，换城市不复用。
  loadSeasonWeather(force) {
    // onLoad 和 onShow 会连续触发，复用同一个请求，避免天气与季节推荐各打两遍
    if (this._weatherPromise) return this._weatherPromise;
    const now = Date.now();
    if (!force && this._weatherAt && now - this._weatherAt < 10 * 60 * 1000) {
      return Promise.resolve();
    }
    let cached = null;
    try {
      cached = wx.getStorageSync('weatherSnapshot_v2');
    } catch (e) {}
    // 缓存也要核对地区：用户换了城市后，不能继续显示上一个城市的天气
    let manualRegion = null;
    try { manualRegion = wx.getStorageSync('weatherRegion'); } catch (e) {}
    const cachedCity = String((cached && cached.data && cached.data.city) || '').replace(/市$/, '');
    const cachedDistrict = String((cached && cached.data && cached.data.district) || '');
    const regionMatched = !manualRegion || !manualRegion.city ||
      (cachedCity === String(manualRegion.city || '').replace(/市$/, '') &&
       (!manualRegion.district || cachedDistrict === manualRegion.district));
    if (!force && regionMatched && cached && cached.at && now - cached.at < 30 * 60 * 1000 && cached.data) {
      this._weatherAt = now;
      this.applyWeather(cached.data, false);
      return Promise.resolve();
    }
    this.setData({ weatherLoading: true });
    const task = this.fetchWeather();
    this._weatherPromise = task;
    task.then(() => {
      if (this._weatherPromise === task) this._weatherPromise = null;
    }, () => {
      if (this._weatherPromise === task) this._weatherPromise = null;
    });
    return task;
  },

  // 取天气：用户手选过城市就优先用它；没选过才申请定位，拒绝定位或失败退回重庆（学校所在地）。
  fetchWeather() {
    // 用户手选过城市就优先用它；没选过才申请定位，定位失败再退回重庆
    let manual = null;
    try {
      manual = wx.getStorageSync('weatherRegion');
    } catch (e) {}
    if (manual && manual.city) {
      this.setData({
        weatherManual: true,
        weatherRegion: [manual.province || '', manual.city || '', manual.district || ''],
        weatherRegionLabel: [manual.city, manual.district].filter(Boolean).join(' · ')
      });
      return this.取天气并应用(null, null, manual);
    }
    return new Promise(resolve => {
      const finish = (lat, lon) => this.取天气并应用(lat, lon).then(resolve);
      wx.getSetting({
        success: setting => {
          if (setting.authSetting && setting.authSetting['scope.userLocation'] === false) {
            finish(null, null);
            return;
          }
          wx.getLocation({
            type: 'wgs84',
            success: loc => finish(loc.latitude, loc.longitude),
            fail: () => finish(null, null)
          });
        },
        fail: () => finish(null, null)
      });
    });
  },

  // 手动选省/市/区：picker mode=region 的 value 是 [省, 市, 区]
  选择天气地区(e) {
    const value = (e.detail && e.detail.value) || [];
    const region = { province: value[0] || '', city: value[1] || value[0] || '', district: value[2] || '' };
    if (!region.city) {
      wx.showToast({ title: '请选择城市', icon: 'none' });
      return;
    }
    try { wx.setStorageSync('weatherRegion', region); } catch (err) {}
    this._weatherAt = 0;
    this._weatherPromise = null;
    this.setData({
      weatherRegion: value,
      weatherManual: true,
      weatherLoading: true,
      weatherRegionLabel: [region.city, region.district].filter(Boolean).join(' · ')
    });
    this.取天气并应用(null, null, region).then(成功 => {
      wx.showToast({ title: 成功 ? '已切换到你选的城市' : '该城市天气暂时取不到', icon: 'none' });
    });
  },

  // 定位成功后按用户经纬度取天气；拒绝定位才退回重庆默认值
  取天气并应用(lat, lon, region) {
    return api.getCurrentWeather(lat, lon, region).then(res => {
      const data = (res && res.data) || res;
      if (!data || data.ok === false || data.temperature === null || data.temperature === undefined) {
        throw new Error('weather unavailable');
      }
      this.applyWeather(data, true);
      return true;
    }).catch(() => {
      this.applyFallbackWeather();
      return false;
    });
  },

  // 天气胶囊可点：重新申请定位并刷新天气，不再永远停在重庆默认值
  重新定位() {
    const 去定位 = () => {
      try { wx.removeStorageSync('weatherRegion'); } catch (e) {}
      this.setData({ weatherLoading: true, weatherManual: false, weatherRegion: [], weatherRegionLabel: '' });
      wx.getLocation({
        type: 'wgs84',
        success: loc => {
          this.取天气并应用(loc.latitude, loc.longitude).then(成功 => {
            wx.showToast({ title: 成功 ? '已按当前位置更新天气' : '天气服务暂时不可用', icon: 'none' });
          });
        },
        fail: err => {
          this.setData({ weatherLoading: false });
          const msg = (err && err.errMsg) || '';
          if (msg.indexOf('auth deny') >= 0 || msg.indexOf('auth denied') >= 0 || msg.indexOf('authorize') >= 0) {
            wx.showModal({
              title: '需要定位权限',
              content: '打开定位后才能按你所在位置显示天气，不会影响其他功能。',
              confirmText: '去设置',
              success: r => {
                if (!r.confirm) return;
                wx.openSetting({
                  success: s => {
                    if (s.authSetting && s.authSetting['scope.userLocation']) 去定位();
                  }
                });
              }
            });
          } else {
            wx.showToast({ title: '定位失败，请稍后再试', icon: 'none' });
          }
        }
      });
    };
    wx.getSetting({
      success: setting => {
        if (setting.authSetting && setting.authSetting['scope.userLocation'] === false) {
          wx.showModal({
            title: '需要定位权限',
            content: '打开定位后才能按你所在位置显示天气，不会影响其他功能。',
            confirmText: '去设置',
            success: r => {
              if (!r.confirm) return;
              wx.openSetting({
                success: s => {
                  if (s.authSetting && s.authSetting['scope.userLocation']) 去定位();
                }
              });
            }
          });
          return;
        }
        去定位();
      },
      fail: 去定位
    });
  },

  // 把天气数据铺到页面：温度/湿度/城市/昼夜、天气舞台元素、地区标签和季节文案，需要时写 30 分钟缓存，最后去拉当季推荐。
  applyWeather(data, cacheIt) {
    const now = new Date();
    const seasonKey = data.season || this.data.seasonKey;
    const seasonName = data.seasonName || this.data.seasonName;
    const seasonEmoji = data.seasonEmoji || this.data.seasonEmoji;
    const isDay = data.isDay !== false;
    const tempNumber = data.temperature === null || data.temperature === undefined ? null : Number(data.temperature);
    const temperature = tempNumber === null || isNaN(tempNumber) ? '--' : tempNumber;
    const humidity = data.humidity === null || data.humidity === undefined ? '' : String(data.humidity);
    const weather = {
      iconKey: data.iconKey || 'partly',
      condition: data.condition || '天气',
      emoji: data.emoji || '⛅',
      temperature: temperature,
      humidity: humidity,
      city: data.city || '',
      isDay: isDay,
      updatedAt: data.updatedAt || '',
      locationSource: data.locationSource || ''
    };
    this._weatherAt = Date.now();
    this.setData({
      weather: weather,
      weatherLocationSource: weather.locationSource || '',
      weatherScene: 生成场景(weather.iconKey, isDay),
      weatherLoading: false,
      weatherRegionLabel: data.regionLabel || weather.city || '',
      seasonKey: seasonKey,
      seasonName: seasonName,
      seasonEmoji: seasonEmoji
    });
    if (cacheIt) {
      try {
        wx.setStorageSync('weatherSnapshot_v2', { at: Date.now(), data: data });
      } catch (e) {}
    }
    this.loadSeasonal(weather);
  },

  // 天气取不到时的兜底：按本机时间给季节和昼夜，城市显示“重庆 · 默认”，舞台用普通多云，仍然照样拉当季推荐。
  applyFallbackWeather() {
    const now = new Date();
    const season = 本地季节(now.getMonth() + 1);
    const isDay = 6 <= now.getHours() && now.getHours() < 18;
    const fallbackWeather = {
      iconKey: 'unknown',
      condition: '天气暂未获取',
      emoji: '🛰️',
      temperature: '--',
      humidity: '',
      city: '重庆',
      isDay: isDay
    };
    this.setData({
      weatherLoading: false,
      seasonKey: season.key,
      seasonName: season.name,
      seasonEmoji: season.emoji,
      weather: fallbackWeather,
      weatherRegionLabel: '重庆 · 默认',
      weatherLocationSource: 'default',
      weatherScene: 生成场景('partly', isDay)
    });
    this.loadSeasonal(fallbackWeather);
  },

  // 按季节 + 天气 + 温度拉当季推荐：先摆 4 道，再补 base64 小图（真机可能因 http 域名校验看不到图），全部菜品留在池子里供“换一批”。
  // 方法：两段取图：先给网络图片地址，再批量取 base64 小图覆盖显示，绕过真机 http 域名校验导致的空白。
  loadSeasonal(weather) {
    const params = {
      season: this.data.seasonKey,
      weather: weather.iconKey || 'partly',
      limit: 10
    };
    if (weather.temperature !== '--') params.temperature = weather.temperature;
    api.getSeasonalRecommendations(params).then(res => {
      const data = (res && res.data) || res || {};
      const items = (data.items || []).map(x => {
        const 网络图 = 图片全地址(x.imageUrl || x.image_url || x.image || '');
        return { ...x, imageFull: 网络图, imageDisplay: 网络图 };
      });
      this._seasonalPool = items;
      this.setData({
        seasonalTitle: data.title || '当季推荐',
        seasonalAdvice: data.advice || '按当季食材和今天的天气挑的',
        seasonalItems: items.slice(0, 4),
        seasonalPoolCount: items.length,
        seasonOffset: 0
      });
      // 真机可能因为局域网 http 域名校验看到空白；补一份随接口返回的 base64 小图
      const ids = items.map(x => x.id).filter(Boolean);
      if (ids.length) {
        菜品缩略图.取菜品缩略图(ids).then(映射 => {
          const 更新后 = items.map(x => ({
            ...x,
            imageDisplay: 映射[String(x.id)] || x.imageFull
          }));
          this._seasonalPool = 更新后;
          const 当前 = (this.data.seasonalItems || []).map(x =>
            更新后.find(y => String(y.id) === String(x.id)) || x
          );
          this.setData({ seasonalItems: 当前 });
        });
      }
    }).catch(() => {
      this._seasonalPool = [];
      this.setData({ seasonalItems: [], seasonalTitle: '', seasonalPoolCount: 0 });
    });
  },

  // 换一批当季推荐：从池子里按 4 道一组轮转，池子不足 4 道就提示都在这里了。
  refreshSeason() {
    const pool = this._seasonalPool || [];
    if (pool.length <= 4) {
      wx.showToast({ title: '今天的好菜都在这里了', icon: 'none' });
      return;
    }
    haptic.light();
    const offset = (this.data.seasonOffset + 4) % pool.length;
    const items = pool.slice(offset).concat(pool.slice(0, offset)).slice(0, 4);
    this.setData({ seasonOffset: offset, seasonalItems: items });
  },

  // 点“秋日润燥小食堂”标题或“整份菜单”，把这一季的菜一次性摊开
  showSeasonMenu() {
    if (!this.data.seasonalItems.length) return;
    haptic.light();
    const tabbar = this.getTabBar && this.getTabBar();
    if (tabbar) tabbar.setData({ hidden: true });
    this.setData({ seasonMenuOpen: true, seasonSheetOpen: false });
  },

  // 关闭整份菜单弹层并恢复底部导航。
  closeSeasonMenu() {
    const tabbar = this.getTabBar && this.getTabBar();
    if (tabbar) tabbar.setData({ hidden: false });
    this.setData({ seasonMenuOpen: false });
  },

  // 点某道季节菜打开详情弹层：热量、蛋白、碳水、脂肪、纤维、维C、钠、价格八项一次列全。
  showSeasonDish(e) {
    const id = e.currentTarget.dataset.id;
    const item = (this._seasonalPool || []).find(x => String(x.id) === String(id));
    if (!item) return;
    haptic.light();
    const tabbar = this.getTabBar && this.getTabBar();
    if (tabbar) tabbar.setData({ hidden: true });
    const n = v => Number(v) || 0;
    this.setData({
      seasonSheetOpen: true,
      seasonMenuOpen: false,
      seasonDish: item,
      seasonAddedMeal: '',
      seasonFacts: [
        { key: 'calories', label: '热量', value: n(item.calories), unit: '千卡', tone: 'amber' },
        { key: 'protein', label: '蛋白质', value: n(item.protein).toFixed(1), unit: 'g', tone: 'orange' },
        { key: 'carbs', label: '碳水', value: n(item.carbs).toFixed(1), unit: 'g', tone: 'blue' },
        { key: 'fat', label: '脂肪', value: n(item.fat).toFixed(1), unit: 'g', tone: 'red' },
        { key: 'fiber', label: '膳食纤维', value: n(item.fiber).toFixed(1), unit: 'g', tone: 'green' },
        { key: 'vitaminC', label: '维生素C', value: n(item.vitaminC).toFixed(1), unit: 'mg', tone: 'pink' },
        { key: 'sodium', label: '钠', value: n(item.sodium).toFixed(0), unit: 'mg', tone: 'gray' },
        { key: 'price', label: '价格', value: n(item.price).toFixed(1), unit: '元', tone: 'gold' }
      ]
    });
  },

  // 关闭季节菜品详情弹层。
  closeSeasonSheet() {
    const tabbar = this.getTabBar && this.getTabBar();
    if (tabbar) tabbar.setData({ hidden: false });
    this.setData({ seasonSheetOpen: false, seasonAdding: false });
  },

  // 空函数，吞掉弹层遮罩的点击/滚动。
  noop() {},

  // 把季节菜直接记进某一餐，后端按份量算总热量/蛋白/价格
  addSeasonToMeal(e) {
    const type = e.currentTarget.dataset.type;
    this._添加菜品到餐(this.data.seasonDish, type);
  },

  // 把整份菜单里的某道菜加进某一餐。
  addSeasonMenuDish(e) {
    const id = e.currentTarget.dataset.id;
    const type = e.currentTarget.dataset.type;
    const dish = (this._seasonalPool || []).find(x => String(x.id) === String(id));
    this._添加菜品到餐(dish, type);
  },

  // 真正加菜：按一份克重把营养和价格提交给用餐记录，成功后提示并可继续加另一餐（弹层不关），再刷新首页数据。
  _添加菜品到餐(dish, type) {
    if (!type || !dish || this.data.seasonAdding) return;
    haptic.light();
    this.setData({ seasonAdding: true });
    api.createMeal({
      mealType: type,
      mealDate: util.todayStr(),
      note: '季节小食堂加入',
      items: [{
        dishName: dish.name,
        portion: 1,
        grams: Number(dish.servingGrams) || 150,
        calories: Number(dish.calories) || 0,
        protein: Number(dish.protein) || 0,
        carbs: Number(dish.carbs) || 0,
        fat: Number(dish.fat) || 0,
        fiber: Number(dish.fiber) || 0,
        vitaminA: Number(dish.vitaminA) || 0,
        vitaminC: Number(dish.vitaminC) || 0,
        calcium: Number(dish.calcium) || 0,
        iron: Number(dish.iron) || 0,
        sodium: Number(dish.sodium) || 0,
        price: Number(dish.price) || 0
      }]
    }).then(() => {
      const 餐名 = { breakfast: '早餐', lunch: '午餐', dinner: '晚餐' }[type] || '这一餐';
      // 不关闭弹层，底部按钮和“继续加另一餐”始终留在原位
      this.setData({ seasonAdding: false, seasonAddedMeal: 餐名 });
      wx.showToast({ title: '已加进今天' + 餐名, icon: 'success' });
      this.loadData();
    }).catch(err => {
      this.setData({ seasonAdding: false });
      wx.showToast({ title: (err && err.message) || '加入失败', icon: 'none' });
    });
  },

  // 把后端数据 + 配置表拼成可以直接渲染的数组
  // 方法：进度算法：摄入 ÷ 目标算百分比并封顶 100%，钠按“不超过”单独标记超标。
  buildNutrients(intake, targets) {
    return NUTRIENT_DEFS.map(def => {
      const value = Number(intake[def.key]) || 0;
      const target = Number(targets[def.key]) || 0;
      const ratio = target > 0 ? value / target : 0;
      const percent = Math.min(Math.round(ratio * 100), 100);

      return {
        key: def.key,
        label: def.label,
        unit: def.unit,
        color: def.color,
        limit: !!def.limit,
        value: Number(value.toFixed(1)),
        target: Math.round(target),
        percent,
        // 钠是“不超过”，超过目标要标红提醒
        over: !!def.limit && ratio > 1
      };
    });
  },

  // 读打卡汇总（连续天数 + 最近徽章预览 5 枚），未登录不请求。
  loadCheckin() {
    const app = getApp();
    if (!app.globalData.token) return;
    api.getCheckinSummary().then(res => {
      const d = (res && res.data) || res || {};
      this.setData({ checkin: { ...d, badgePreview: (d.badges || []).slice(0, 5) } });
    }).catch(() => {});
  },

  // ===== 今日饮水：8 杯 × 250ml，本地按天保存，换天自动重新开始 =====
  取水日期() {
    const d = new Date();
    return d.getFullYear() + '-' + (d.getMonth() + 1) + '-' + d.getDate();
  },

  // 读今日饮水：同一天就恢复毫升数和记录，换天从 0 开始。
  loadWater() {
    const saved = wx.getStorageSync('water_log');
    const today = this.取水日期();
    const sameDay = saved && saved.date === today;
    const ml = sameDay ? (Number(saved.ml) || (Number(saved.count) || 0) * 250) : 0;
    const records = sameDay && Array.isArray(saved.records) ? saved.records : [];
    this.刷新饮水(ml, false, records);
  },

  // 刷新饮水状态：8 杯刻度、毫升数（0–6000 安全区间）、完成百分比、是否达标、最近 6 条记录，并写回本地；同时按情况提示“达标/已撤销/已记录”。
  // 方法：本地按天存储：毫升数限幅 0–6000，写进 water_log（日期 + 毫升 + 记录），换天自动重置。
  刷新饮水(ml, 提示, records) {
    const 安全毫升 = Math.max(0, Math.min(6000, Math.round(Number(ml) || 0)));
    const cups = Array.from({ length: 8 }, (_, i) => ({ id: i, filled: 安全毫升 >= (i + 1) * 250 }));
    const list = (records || []).filter(x => x && Number(x.ml) > 0);
    this._水记录 = list.slice(-30);
    this.setData({
      waterCups: cups,
      waterMl: 安全毫升,
      waterPercent: Math.min(100, Math.round(安全毫升 / this.data.waterTarget * 100)),
      waterDone: 安全毫升 >= this.data.waterTarget,
      waterRecords: this._水记录.slice(-6).reverse()
    });
    wx.setStorageSync('water_log', { date: this.取水日期(), ml: 安全毫升, records: this._水记录 });
    if (!提示 || 提示 === false) return;
    if (安全毫升 >= this.data.waterTarget) {
      wx.showToast({ title: '今日饮水达标 🎉', icon: 'none' });
    } else if (提示 === 'undo') {
      wx.showToast({ title: '已撤销这条饮水', icon: 'none' });
    } else {
      wx.showToast({ title: '已记录 ' + 提示, icon: 'none' });
    }
  },

  // 追加一条饮水记录并刷新。
  记一条饮水(ml, label) {
    const 增量 = Math.max(0, Math.round(Number(ml) || 0));
    if (!增量) return;
    const records = (this._水记录 || []).slice();
    records.push({ ml: 增量, label: label || '饮水', time: this.取水时间() });
    this.刷新饮水(this.data.waterMl + 增量, 增量 + 'ml', records);
  },

  // 快捷加 250ml 一杯。
  加一杯水() {
    haptic.light();
    this.记一条饮水(250, '水杯 250ml');
  },

  // 选一种常见瓶装规格记录（250/380/500/550/1000ml）。
  选瓶装水(e) {
    const ml = Number(e.currentTarget.dataset.ml) || 0;
    const label = e.currentTarget.dataset.label || '瓶装水';
    haptic.light();
    this.setData({ waterBottleOpen: false });
    this.记一条饮水(ml, label);
  },

  // 展开/收起瓶装水选择。
  打开瓶装水() {
    this.setData({ waterBottleOpen: !this.data.waterBottleOpen });
  },

  // 自定义毫升数记录，限制 1–3000ml。
  自定义饮水量() {
    wx.showModal({
      title: '自定义饮水量（ml）',
      editable: true,
      placeholderText: '例如 300、450、600',
      confirmText: '记录',
      success: res => {
        if (!res.confirm) return;
        const ml = Number(String(res.content || '').replace(/[^\d]/g, ''));
        if (!ml || ml > 3000) {
          wx.showToast({ title: '请输入 1–3000 之间的毫升数', icon: 'none' });
          return;
        }
        this.记一条饮水(ml, '自定义 ' + ml + 'ml');
      }
    });
  },

  // 撤销最近一条饮水（列表是倒序展示，所以要把展示下标换算回真实下标）。
  撤销饮水记录(e) {
    const index = Number(e.currentTarget.dataset.index);
    const records = (this._水记录 || []).slice();
    const realIndex = records.length - 1 - index;
    if (!records[realIndex]) return;
    const ml = Number(records[realIndex].ml) || 0;
    records.splice(realIndex, 1);
    haptic.light();
    this.刷新饮水(Math.max(0, this.data.waterMl - ml), 'undo', records);
  },

  // 点某杯刻度：已经到这一杯就减 250ml，没到就补齐到这一杯的毫升数。
  toggleWater(e) {
    const index = Number(e.currentTarget.dataset.index);
    if (Number.isNaN(index)) return;
    haptic.light();
    const target = (index + 1) * 250;
    if (this.data.waterMl >= target) {
      this.刷新饮水(Math.max(0, this.data.waterMl - 250), 'undo', (this._水记录 || []).slice());
    } else {
      this.记一条饮水(target - this.data.waterMl, '补到 ' + target + 'ml');
    }
  },

  // 生成 HH:mm 的饮水时间戳。
  取水时间() {
    const d = new Date();
    const hh = (d.getHours() < 10 ? '0' : '') + d.getHours();
    const mm = (d.getMinutes() < 10 ? '0' : '') + d.getMinutes();
    return hh + ':' + mm;
  },

  // 首页打卡：今天已打过就跳去打卡页看徽章；成功后刷新打卡数据（含徽章预览，避免徽章条突然变空）。
  // 方法：状态机：已打卡直接跳打卡页，正在请求时忽略连点，成功后整包替换打卡数据（含徽章预览）。
  打卡() {
    if (this.data.checkingIn || (this.data.checkin && this.data.checkin.todayDone)) {
      if (this.data.checkin && this.data.checkin.todayDone) {
        轻触跳转('/页面/营养打卡/营养打卡');
      }
      return;
    }
    this.setData({ checkingIn: true });
    api.doCheckin().then(res => {
      this.setData({ checkingIn: false });
      if (res && res.ok === false) {
        wx.showToast({ title: res.message || '打卡失败', icon: 'none' });
        return;
      }
      const d = (res && res.data) || {};
      // 首页也要保留徽章预览；否则打卡成功后徽章条会突然变空
      this.setData({ checkin: { ...d, badgePreview: (d.badges || []).slice(0, 5) } });
      wx.showToast({ title: '连续打卡 ' + (d.streak || 1) + ' 天', icon: 'success' });
    }).catch(() => {
      this.setData({ checkingIn: false });
      wx.showToast({ title: '网络异常，打卡失败', icon: 'none' });
    });
  },

  // 进营养打卡页。
  goCheckin() {
    轻触跳转('/页面/营养打卡/营养打卡');
  },

  // 进营养排行榜页。
  goRank() {
    轻触跳转('/页面/营养排行榜/营养排行榜');
  },

  // 滚动定位到饮水卡片（用节点位置 + 页面滚动偏移算出来）。
  scrollToWater() {
    haptic.light();
    const query = wx.createSelectorQuery();
    query.select('.water-card').boundingClientRect();
    query.selectViewport().scrollOffset();
    query.exec(res => {
      const rect = res && res[0];
      const viewport = res && res[1];
      if (!rect || !viewport) return;
      wx.pageScrollTo({
        scrollTop: Math.max(0, viewport.scrollTop + rect.top - 24),
        duration: 320
      });
    });
  },

  // 进饮食预算页。
  goBudget() {
    轻触跳转('/页面/饮食预算/饮食预算');
  },

  // 进饮食计划页。
  goPlan() {
    轻触跳转('/页面/饮食计划/饮食计划');
  },

  // 进营养报告页。
  goReport() {
    轻触跳转('/页面/营养报告/营养报告');
  },

  // 拉今日和本周数据：并行请求但用 8 秒兜底（穿透抖动或后端未响应时首页也不能一直白屏）；拼出 9 项营养进度、热量完成度和钠提示，取不到就用一套默认目标兜底。
  // 方法：并行 + 兜底：Promise.all 同时拉今日与本周，外套 Promise.race 加 8 秒超时，接口抖动时首页也不会一直白屏。
  loadData() {
    // 兜底：接口再慢（穿透抖动、后端未响应）也不能让首页一直白屏，8 秒后先放行
    return Promise.race([
      Promise.all([
        api.getDailyStats(),
        api.getWeeklyStats()
      ]),
      new Promise(resolve => setTimeout(() => resolve(null), 8000))
    ]).then(res => {
      if (!res) {
        this.setData({ isLoading: false });
        return;
      }
      const [daily, weekly] = res;
      const d = daily.data || daily;
      const w = weekly.data || weekly;

      const targets = d.targets || {
        calories: 2000, protein: 60, carbs: 250, fat: 65,
        fiber: 25, vitaminA: 800, vitaminC: 100, calcium: 800, iron: 12, sodium: 2000
      };
      const intake = d.intake || {
        calories: 0, protein: 0, carbs: 0, fat: 0,
        fiber: 0, vitaminA: 0, vitaminC: 0, calcium: 0, iron: 0, sodium: 0
      };

      const nutrients = this.buildNutrients(intake, targets);
      const sodium = nutrients.find(n => n.key === 'sodium');

      let sodiumTip = '';
      if (sodium) {
        sodiumTip = sodium.over
          ? `今日钠摄入 ${sodium.value}mg，已超过建议上限 ${sodium.target}mg，注意少盐`
          : `今日钠摄入 ${sodium.value}mg，建议不超过 ${sodium.target}mg`;
      }

      this.setData({
        daily: { ...d, intake, targets },
        weekly: w.days || [],
        caloriePercent: Math.min(Math.round(intake.calories / targets.calories * 100), 100),
        nutrients,
        sodiumTip,
        isLoading: false
      });
    }).catch(() => {
      this.setData({ isLoading: false });
    });
  },

  // 昨天营养结余：完成度低 → 让用户选补不补；完成度高 → 只弹鼓励
  check补偿() {
    const app = getApp();
    if (!app.globalData.token) return;
    api.getCompensationPrompt().then(res => {
      if (!res || !res.show) return;
      this.setData({
        compensation: res,
        compensationChoice: res.kind === 'praise' ? true : !!res.acceptDefault
      });
    }).catch(() => {});
  },

  // 切换“补 / 不补”的选择。
  切换补偿选择(e) {
    const value = e.currentTarget.dataset.value;
    this.setData({ compensationChoice: value === 'yes' });
  },

  // 提交补偿决定，成功后清掉弹窗并重拉首页数据（目标可能被叠加）。
  确认补偿() {
    if (this.data.compensationSubmitting || !this.data.compensation) return;
    this.setData({ compensationSubmitting: true });
    api.decideCompensation(this.data.compensationChoice).then(res => {
      this.setData({ compensation: null, compensationSubmitting: false });
      wx.showToast({ title: res.message || '已记下', icon: 'none' });
      // 目标可能被叠加，重新拉一遍首页数据
      this.loadData();
    }).catch(() => {
      this.setData({ compensationSubmitting: false });
      wx.showToast({ title: '网络异常，稍后再试', icon: 'none' });
    });
  },

  // 识别页已经从底部 tab 挪到「快捷操作」里，普通页面用 navigateTo
  goRecognize() {
    轻触跳转('/页面/拍照识别/拍照识别');
  },

  // 进智能推荐页。
  goRecommend() {
    轻触跳转('/页面/智能推荐/智能推荐');
  },

  // 进运动消耗页。
  goExercise() {
    轻触跳转('/页面/运动消耗/运动消耗');
  },

  // 进健康评测页。
  goAssessment() {
    轻触跳转('/页面/健康评测/健康评测');
  },

  // 进营养问答页。
  goAi() {
    轻触跳转('/页面/营养问答/营养问答');
  },

  // 记录页已经从底部 tab 挪到「快捷操作」里，普通页面用 navigateTo
  goRecords() {
    轻触跳转('/页面/饮食记录/饮食记录');
  }
});
