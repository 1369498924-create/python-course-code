const api = require('../../接口/接口请求.js');
const util = require('../../功能实现/工具.js');

const MEALS = [
  { key: 'breakfast', name: '早餐', hint: '30% 热量', icon: '早' },
  { key: 'lunch', name: '午餐', hint: '40% 热量', icon: '午' },
  { key: 'dinner', name: '晚餐', hint: '30% 热量', icon: '晚' }
];

Page({
  data: {
    date: '',
    meals: MEALS,
    plans: {},
    loading: true,
    generating: '',
    budget: 18,
    style: '均衡'
  },

  onLoad() {
    this.setData({ date: util.todayStr() });
    this.loadPlans();
  },

  loadPlans() {
    this.setData({ loading: true });
    api.getDietPlans(this.data.date).then(res => {
      const map = {};
      ((res && res.data) || []).forEach(p => { map[p.mealType] = p; });
      this.setData({ plans: map, loading: false });
    }).catch(() => this.setData({ loading: false }));
  },

  onBudget(e) {
    this.setData({ budget: Number(e.detail.value) || 0 });
  },

  onStyle(e) {
    this.setData({ style: e.currentTarget.dataset.style });
  },

  generate(e) {
    const mealType = e.currentTarget.dataset.meal;
    if (this.data.generating) return;
    this.setData({ generating: mealType });
    api.generateDietPlan({
      date: this.data.date, mealType, budget: this.data.budget, style: this.data.style
    }).then(res => {
      const plan = (res && res.data) || {};
      this.setData({
        ['plans.' + mealType]: plan,
        generating: ''
      });
      wx.showToast({ title: '搭配已生成', icon: 'success' });
    }).catch(err => {
      this.setData({ generating: '' });
      wx.showToast({ title: (err && err.message) || '生成失败', icon: 'none' });
    });
  },

  apply(e) {
    const id = Number(e.currentTarget.dataset.id);
    const mealType = e.currentTarget.dataset.meal;
    if (!id) return;
    api.applyDietPlan(id).then(res => {
      const data = (res && res.data) || {};
      return api.createMeal({
        mealType: data.mealType || mealType,
        mealDate: data.date || this.data.date,
        note: '来自饮食计划',
        items: (data.items || []).map(i => ({
          dishName: i.name,
          portion: i.portion || 1,
          grams: i.servingGrams || 0,
          calories: i.caloriesPer100g || i.calories || 0,
          protein: i.proteinPer100g || i.protein || 0,
          carbs: i.carbsPer100g || i.carbs || 0,
          fat: i.fatPer100g || i.fat || 0,
          fiber: i.fiberPer100g || i.fiber || 0,
          sodium: i.sodiumPer100g || i.sodium || 0,
          price: i.price || 0
        }))
      });
    }).then(() => {
      this.setData({ ['plans.' + mealType + '.status']: 'applied' });
      wx.showToast({ title: '已记录到饮食', icon: 'success' });
    }).catch(err => {
      wx.showToast({ title: (err && err.message) || '记录失败', icon: 'none' });
    });
  },

  remove(e) {
    const id = Number(e.currentTarget.dataset.id);
    const mealType = e.currentTarget.dataset.meal;
    if (!id) return;
    wx.showModal({
      title: '删除这份搭配？',
      content: '只会删除计划，不会删除已经记录的饮食。',
      success: res => {
        if (!res.confirm) return;
        api.deleteDietPlan(id).then(() => {
          const plans = { ...this.data.plans };
          delete plans[mealType];
          this.setData({ plans });
        }).catch(() => wx.showToast({ title: '删除失败', icon: 'none' }));
      }
    });
  },

  openReport() {
    wx.navigateTo({ url: '/页面/营养报告/营养报告' });
  }
});
