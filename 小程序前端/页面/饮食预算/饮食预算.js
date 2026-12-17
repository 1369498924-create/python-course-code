// 【模块职责】职责：每餐预算页，算这一天各餐花多少钱、还能加几道菜，帮学生在有限生活费里吃够营养。
// 上游：首页“预算”入口、食堂菜单与推荐页的预算入口。
// 下游：getBudgetSummary（预算概览，读用餐记录的金额汇总）、推荐/菜品接口（在预算内选菜）。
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

  // 每次显示都重新拉预算和套餐，保证刚保存的预算回来立刻生效。
  onShow() {
    this.loadAll();
  },

  // 一次拉两件事：预算概况（总预算 + 早午晚分餐预算）回填输入框；当前餐次的可选套餐、筛选条件和提示语。任一步失败只提示，不卡页面。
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

  // 总预算输入框变化。
  onBudgetInput(e) {
    this.setData({ budgetInput: e.detail.value });
  },

  // 早/午/晚分餐预算输入，按 data-key 落到对应字段。
  onMealBudgetInput(e) {
    const key = e.currentTarget.dataset.key;
    const field = { breakfast: 'breakfastInput', lunch: 'lunchInput', dinner: 'dinnerInput' }[key];
    if (field) this.setData({ [field]: e.detail.value });
  },

  // 保存预算：总预算和分餐预算至少填一项、单项不超过 999 元，全部通过才提交，成功后重新加载概况。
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

  // 切换早餐 / 午餐 / 晚餐 / 加餐，并重新拉该餐的套餐。
  switchMeal(e) {
    const mealType = e.currentTarget.dataset.key;
    if (mealType === this.data.mealType) return;
    this.setData({ mealType, isLoading: true });
    this.loadAll();
  },

  // 点某个风格套餐：先弹确认框列出菜名、价格和适配说明（为什么推荐这套），确认后才写入饮食。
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

  // 把选中的套餐写成一条用餐记录，成功后重新拉预算概况，已花金额和剩余会同步变化。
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

  // 跳到饮食记录页核对刚记进去的这一餐。
  goRecords() {
    wx.navigateTo({ url: '/页面/饮食记录/饮食记录' });
  }
});
