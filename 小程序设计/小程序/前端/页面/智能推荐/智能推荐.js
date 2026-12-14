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

  onShow() {
    const hour = new Date().getHours();
    const guess = hour < 10 ? 'breakfast' : (hour < 16 ? 'lunch' : 'dinner');
    const type = this.data.mealData ? this.data.mealType : guess;
    this.setData({ mealType: type });
    this.loadMeal(type);
  },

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

  switchMeal(e) {
    const mealType = e.currentTarget.dataset.key;
    if (mealType === this.data.mealType) return;
    this.loadMeal(mealType);
  },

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

  goCanteen() {
    wx.switchTab({ url: '/页面/食堂菜单/食堂菜单' });
  },

  goProfile() {
    wx.switchTab({ url: '/页面/健康档案/健康档案' });
  }
});
