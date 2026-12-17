// 【模块职责】职责：按天/按餐给出吃什么、吃多少的计划，方便照着点菜。
// 上游：首页“饮食计划”入口、饮食预算页的“按计划吃”。
// 下游：饮食计划接口（读每日目标与推荐）、createMeal（按计划一键记进用餐记录）。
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

  // 记录今天日期，并加载当天已经生成的早、午、晚计划。
  onLoad() {
    this.setData({ date: util.todayStr() });
    this.loadPlans();
  },

  // 拉当天计划并按餐次整理成对象，模板里直接 plans.breakfast 取用。
  loadPlans() {
    this.setData({ loading: true });
    api.getDietPlans(this.data.date).then(res => {
      const map = {};
      ((res && res.data) || []).forEach(p => { map[p.mealType] = p; });
      this.setData({ plans: map, loading: false });
    }).catch(() => this.setData({ loading: false }));
  },

  // 读预算输入框的值，非数字按 0 处理。
  onBudget(e) {
    this.setData({ budget: Number(e.detail.value) || 0 });
  },

  // 切换搭配风格（均衡 / 高蛋白 / 低脂 / 省钱），只改选择不立即请求。
  onStyle(e) {
    this.setData({ style: e.currentTarget.dataset.style });
  },

  // 给某一餐生成搭配：请求期间锁住按钮防止连点；成功后只替换这一餐的计划并提示已生成。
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

  // 采用某份计划：先调 applyPlan 标记采用并取回菜品明细，再把明细折成一条用餐记录（带上每 100 克营养，由后端按克重折算），成功后把这份计划标成已采用。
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

  // 删除某份计划：弹窗确认，只删计划不删已经记录的饮食，删完从本地 map 里移除。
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

  // 跳到营养报告页查看统计结果。
  openReport() {
    wx.navigateTo({ url: '/页面/营养报告/营养报告' });
  }
});
