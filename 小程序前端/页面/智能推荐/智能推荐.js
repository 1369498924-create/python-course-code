// 【模块职责】职责：按餐次给出推荐菜（带匹配分、推荐等级、过敏原提示），可标记“这餐没吃”把目标顺延到下一餐，也可把推荐的菜直接记进这一餐。
// 上游：首页“智能推荐”快捷入口。
// 下游：推荐接口（后端个性化推荐：余弦缺口匹配 + 协同过滤）、createMeal（写用餐记录）、getProfile（档案不全时引导去补）；分数与目标来自每日营养统计。
const api = require('../../接口/接口请求.js');

const MEAL_TABS = [
  { key: 'breakfast', label: '早餐', emoji: '🌅', hint: '好消化' },
  { key: 'lunch', label: '午餐', emoji: '☀️', hint: '吃主力' },
  { key: 'dinner', label: '晚餐', emoji: '🌙', hint: '清淡点' }
];

Page({
  data: {
    mealTabs: MEAL_TABS,
    mealType: 'lunch',
    mealData: null,
    dishes: [],
    skipFlags: {},
    skipText: '',
    calPercent: 0,
    proteinPercent: 0,
    isLoading: true,
    adding: false,
    needsProfile: false
  },

  // 每次进来按当前钟点猜该吃哪一餐（10 点前早餐、16 点前午餐、之后晚餐）；已经加载过就沿用用户点的餐次，不覆盖用户选择。
  onShow() {
    const hour = new Date().getHours();
    const guess = hour < 10 ? 'breakfast' : (hour < 16 ? 'lunch' : 'dinner');
    const type = this.data.mealData ? this.data.mealType : guess;
    this.setData({ mealType: type });
    this.loadMeal(type);
  },

  // 给推荐结果补展示字段：排名、分数和百分比、推荐等级（90 分以上强烈推荐、75 以下只是可选）、蛋白和价格保留一位小数、过敏原拼成一行。
  // 方法：分数分级：匹配分转百分比，≥90 标强烈推荐、<75 标可选，蛋白与价格保留一位小数。
  decorate(dish, index) {
    const score = Math.round(Number(dish.score) || 80);
    let level = 'good';
    let levelText = '推荐';
    if (score >= 90) {
      level = 'top';
      levelText = '强烈推荐';
    } else if (score < 75) {
      level = 'normal';
      levelText = '可选';
    }
    return {
      ...dish,
      rank: index + 1,
      scoreText: score,
      scorePercent: Math.min(score, 100),
      level,
      levelText,
      proteinText: Number(Number(dish.protein).toFixed(1)),
      priceText: Number(Number(dish.price || 0).toFixed(1)),
      allergenText: (dish.allergens || []).join(' · ')
    };
  },

  // 加载某一餐的推荐：先切餐次高亮再读缓存（否则命中缓存时高亮还停在上餐）；跳过标记、忌口一起作为参数；请求结果按餐次+跳过组合缓存，来回切不用重复请求。
  // 方法：组合缓存：缓存键 = 餐次 + 跳过标记，来回切餐不重复请求；命中缓存时也要先切高亮，避免高亮和内容错位。
  loadMeal(mealType, force) {
    const skipMeals = Object.keys(this.data.skipFlags).join(',');
    const cache = this.data.mealCache || {};
    const key = mealType + '|' + skipMeals;
    // 先切高亮，再读缓存；否则命中缓存时上面的餐次高亮还停在上一餐
    this.setData({ mealType });
    if (!force && cache[key]) {
      this.applyMeal(cache[key]);
      return;
    }
    this.setData({ isLoading: true });
    const exclude = wx.getStorageSync('excludeAllergens') || [];
    const params = { mealType, skipMeals };
    if (exclude.length) params.excludeAllergen = exclude.join(',');
    api.getRecommendation(params).then(res => {
      const d = res && res.data && !res.recommendedDishes ? res.data : res;
      cache[key] = d;
      this.setData({ mealCache: cache });
      this.applyMeal(d);
    }).catch(() => {
      this.setData({ isLoading: false });
      wx.showToast({ title: '推荐加载失败，检查网络', icon: 'none' });
    });
  },

  // 把推荐结果铺开：算本餐热量和蛋白已完成百分比（超 100 按 100 封顶）、把“请先完善健康档案”的提示识别成引导去补资料的标记。
  applyMeal(d) {
    const recommendation = (d && d.recommendation) || '';
    const list = (d && d.recommendedDishes) || [];
    const skipKeys = Object.keys(this.data.skipFlags);
    const skipText = skipKeys.map(k => MEAL_TABS.find(t => t.key === k).label).join('、');
    const mt = (d && d.mealTargets) || {};
    const mi = (d && d.mealIntake) || {};
    const calPercent = mt.calories > 0 ? Math.min(Math.round((mi.calories || 0) / mt.calories * 100), 100) : 0;
    const proteinPercent = mt.protein > 0 ? Math.min(Math.round((mi.protein || 0) / mt.protein * 100), 100) : 0;
    this.setData({
      mealData: d,
      dishes: list.map((dish, i) => this.decorate(dish, i)),
      calPercent,
      proteinPercent,
      needsProfile: recommendation.indexOf('请先完善健康档案') >= 0,
      isLoading: false,
      skipText: skipText ? skipText + '已标记没吃' : ''
    });
  },

  // 切早餐/午餐/晚餐，走 loadMeal 复用缓存。
  switchMeal(e) {
    const mealType = e.currentTarget.dataset.key;
    if (mealType === this.data.mealType) return;
    this.loadMeal(mealType);
  },

  // 标记这一餐没吃：打开标记后营养目标顺延到下一餐并自动切过去；取消标记则重新请求本餐推荐。
  toggleSkip(e) {
    const current = this.data.mealType;
    const skipFlags = { ...this.data.skipFlags };
    if (e.detail.value) {
      delete skipFlags[current];
      this.setData({ skipFlags });
      this.loadMeal(current, true);
      return;
    }
    skipFlags[current] = true;
    this.setData({ skipFlags });
    const next = current === 'breakfast' ? 'lunch' : (current === 'lunch' ? 'dinner' : '');
    if (next) {
      wx.showToast({ title: '已把这一餐的营养顺延到' + (next === 'lunch' ? '午餐' : '晚餐'), icon: 'none' });
      setTimeout(() => this.loadMeal(next), 400);
    } else {
      this.loadMeal(current, true);
    }
  },

  // 点某道推荐菜：弹确认框写清每 100 克热量、一份多少克多少千卡、三大营养素，确认才加进这一餐。
  addDish(e) {
    if (this.data.adding) return;
    const id = e.currentTarget.dataset.id;
    const dish = this.data.dishes.find(d => String(d.id) === String(id));
    if (!dish) return;
    const mealLabel = (MEAL_TABS.find(t => t.key === this.data.mealType) || {}).label || '这一餐';
    wx.showModal({
      title: dish.name + ' ¥' + dish.priceText,
      content: '每100克 ' + dish.calories + ' 千卡，一份约' + (dish.servingGrams || 150) + 'g（' + (dish.servingCalories || dish.calories) + ' 千卡）\n蛋白 ' + dish.proteinText + 'g/100g · 碳水 ' + dish.carbs + 'g/100g · 脂肪 ' + dish.fat + 'g/100g\n加进' + mealLabel + '后会自动算营养和花费。',
      confirmText: '加进这餐',
      cancelText: '再看看',
      success: (r) => {
        if (r.confirm) this.saveDish(dish, mealLabel);
      }
    });
  },

  // 把推荐的这道菜按一份克重写进用餐记录（带齐十项营养），成功后清空缓存并重新拉本餐推荐，进度条随之更新。
  saveDish(dish, mealLabel) {
    this.setData({ adding: true });
    api.createMeal({
      mealType: this.data.mealType,
      note: '从三餐推荐加入',
      items: [{
        dishName: dish.name,
        name: dish.name,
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
      this.setData({ adding: false });
      wx.showToast({ title: '已加进' + mealLabel, icon: 'success' });
      this.setData({ mealCache: {} });
      this.loadMeal(this.data.mealType, true);
    }).catch(() => {
      this.setData({ adding: false });
      wx.showToast({ title: '加入失败，检查网络', icon: 'none' });
    });
  },

  // 切到食堂菜单页自己挑菜。
  goCanteen() {
    wx.switchTab({ url: '/页面/食堂菜单/食堂菜单' });
  },

  // 切到健康档案页补资料（档案不全时推荐会退化）。
  goProfile() {
    wx.switchTab({ url: '/页面/健康档案/健康档案' });
  }
});
