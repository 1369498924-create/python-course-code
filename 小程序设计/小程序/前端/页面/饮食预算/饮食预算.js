const api = require('../../接口/接口请求.js');

Page({
  data: {
    budgetInput: '',
    breakfastInput: '',
    lunchInput: '',
    dinnerInput: '',
    summary: null,
    packages: [],
    filters: [],
    note: '',
    mealType: 'lunch',
    mealTypes: [
      { key: 'breakfast', label: '早餐' },
      { key: 'lunch', label: '午餐' },
      { key: 'dinner', label: '晚餐' },
      { key: 'snack', label: '加餐' }
    ],
    isLoading: true,
    saving: false,
    applying: false
  },

  onShow() {
    this.loadAll();
  },

  loadAll() {
    this.setData({ isLoading: true });
    return api.getBudgetSummary(this.data.mealType).then(res => {
      const d = (res && res.data) || res || {};
      const mb = d.mealBudgets || {};
      this.setData({
        summary: d,
        budgetInput: d.budget > 0 ? String(d.budget) : '',
        breakfastInput: mb.breakfast > 0 ? String(mb.breakfast) : '',
        lunchInput: mb.lunch > 0 ? String(mb.lunch) : '',
        dinnerInput: mb.dinner > 0 ? String(mb.dinner) : ''
      });
      return api.getBudgetPackages(this.data.mealType);
    }).then(res => {
      const d = (res && res.data) || res || {};
      this.setData({
        packages: d.packages || [],
        filters: d.filters || [],
        note: d.note || '',
        summary: d.ready !== undefined ? d : this.data.summary,
        isLoading: false
      });
    }).catch(() => {
      this.setData({ isLoading: false });
      wx.showToast({ title: '预算数据加载失败', icon: 'none' });
    });
  },

  onBudgetInput(e) {
    this.setData({ budgetInput: e.detail.value });
  },

  onMealBudgetInput(e) {
    const key = e.currentTarget.dataset.key;
    const field = { breakfast: 'breakfastInput', lunch: 'lunchInput', dinner: 'dinnerInput' }[key];
    if (field) this.setData({ [field]: e.detail.value });
  },

  saveBudget() {
    const total = Number(this.data.budgetInput) || 0;
    const breakfast = Number(this.data.breakfastInput) || 0;
    const lunch = Number(this.data.lunchInput) || 0;
    const dinner = Number(this.data.dinnerInput) || 0;
    if (!(total > 0) && !(breakfast + lunch + dinner > 0)) {
      wx.showToast({ title: '总预算或早/午/晚至少填一个', icon: 'none' });
      return;
    }
    if (total > 999 || breakfast > 999 || lunch > 999 || dinner > 999) {
      wx.showToast({ title: '单项预算最多 999 元', icon: 'none' });
      return;
    }
    this.setData({ saving: true });
    api.saveMealBudget({
      budget: total,
      breakfast,
      lunch,
      dinner
    }).then(res => {
      this.setData({ saving: false });
      wx.showToast({ title: '预算已保存', icon: 'success' });
      this.loadAll();
    }).catch(() => {
      this.setData({ saving: false });
      wx.showToast({ title: '保存失败，检查网络', icon: 'none' });
    });
  },

  switchMeal(e) {
    const mealType = e.currentTarget.dataset.key;
    if (mealType === this.data.mealType) return;
    this.setData({ mealType, isLoading: true });
    this.loadAll();
  },

  choosePackage(e) {
    if (this.data.applying) return;
    const style = e.currentTarget.dataset.style;
    const pkg = this.data.packages.find(p => p.style === style);
    if (!pkg) return;
    const item = pkg.dishes.map(d => d.name).join('、');
    wx.showModal({
      title: pkg.styleName + ' ¥' + pkg.price.toFixed(1),
      content: item + '\n\n' + pkg.fitText,
      confirmText: '记入这餐',
      cancelText: '再看看',
      success: (r) => {
        if (r.confirm) this.applyPackage(pkg);
      }
    });
  },

  applyPackage(pkg) {
    this.setData({ applying: true });
    api.applyBudgetPackage(this.data.mealType, pkg.style).then(res => {
      this.setData({ applying: false });
      if (res && res.ok === false) {
        wx.showToast({ title: res.message || '下单失败', icon: 'none' });
        return;
      }
      wx.showToast({ title: res.message || '已记入', icon: 'success' });
      this.loadAll();
    }).catch(() => {
      this.setData({ applying: false });
      wx.showToast({ title: '网络异常，下单失败', icon: 'none' });
    });
  },

  goRecords() {
    wx.navigateTo({ url: '/页面/饮食记录/饮食记录' });
  }
});
