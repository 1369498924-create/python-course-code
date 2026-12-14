const api = require('../../接口/接口请求.js');
const util = require('../../功能实现/工具.js');

// 从今天往前推 offset 天，返回 YYYY-MM-DD
function 日期偏移(offset) {
  const d = new Date();
  d.setDate(d.getDate() - offset);
  const m = ('0' + (d.getMonth() + 1)).slice(-2);
  const day = ('0' + d.getDate()).slice(-2);
  return d.getFullYear() + '-' + m + '-' + day;
}

Page({
  data: {
    currentDate: '',
    meals: [],
    groupedMeals: {},
    totalCalories: 0,
    isLoading: true,
    exporting: false,
    exportStart: '',
    exportEnd: '',
    today: ''
  },

  onShow() {
    const today = util.todayStr();
    const patch = { currentDate: today, today };
    // 第一次进入给一个默认范围：最近 30 天；之后保留用户上次选择
    if (!this.data.exportStart) patch.exportStart = 日期偏移(29);
    if (!this.data.exportEnd) patch.exportEnd = today;
    this.setData(patch);
    this.loadMeals(today);
  },

  loadMeals(date) {
    this.setData({ isLoading: true });
    api.getMeals({ date }).then(res => {
      const meals = res.data || res.meals || [];
      const grouped = { breakfast: [], lunch: [], dinner: [], snack: [] };
      let total = 0;
      meals.forEach(m => {
        if (grouped[m.mealType]) {
          grouped[m.mealType].push(m);
          total += Number(m.totalCalories || 0);
        }
      });
      this.setData({
        meals,
        groupedMeals: grouped,
        totalCalories: Math.round(total),
        isLoading: false
      });
    }).catch(() => {
      this.setData({ isLoading: false });
    });
  },

  onDateChange(e) {
    this.setData({ currentDate: e.detail.value });
    this.loadMeals(e.detail.value);
  },

  deleteMeal(e) {
    const id = e.currentTarget.dataset.id;
    wx.showModal({
      title: '确认删除',
      content: '确定要删除这条记录吗？',
      success: (res) => {
        if (res.confirm) {
          api.deleteMeal(id).then(() => {
            wx.showToast({ title: '已删除', icon: 'success' });
            this.loadMeals(this.data.currentDate);
          });
        }
      }
    });
  },

  goRecognize() {
    wx.navigateTo({ url: '/页面/拍照识别/拍照识别' });
  },

  // 选择导出开始日期；如果开始晚于结束，就把结束同步到开始
  onExportStartChange(e) {
    const start = e.detail.value;
    const end = this.data.exportEnd && start > this.data.exportEnd ? start : this.data.exportEnd;
    this.setData({ exportStart: start, exportEnd: end });
  },

  // 选择导出结束日期；如果结束早于开始，就把开始同步到结束
  onExportEndChange(e) {
    const end = e.detail.value;
    const start = this.data.exportStart && end < this.data.exportStart ? end : this.data.exportStart;
    this.setData({ exportStart: start, exportEnd: end });
  },

  选最近7天() {
    this.setData({ exportStart: 日期偏移(6), exportEnd: util.todayStr() });
  },

  选最近30天() {
    this.setData({ exportStart: 日期偏移(29), exportEnd: util.todayStr() });
  },

  选本月() {
    const today = util.todayStr();
    this.setData({ exportStart: today.slice(0, 7) + '-01', exportEnd: today });
  },

  // 导出 Excel 给医生：按页面选择的起止日期下载并打开
  导出Excel() {
    if (this.data.exporting) return;
    const start = this.data.exportStart;
    const end = this.data.exportEnd;
    if (!start || !end) {
      wx.showToast({ title: '先选择开始和结束日期', icon: 'none' });
      return;
    }
    if (start > end) {
      wx.showToast({ title: '开始日期不能晚于结束日期', icon: 'none' });
      return;
    }
    this.下载Excel(start, end);
  },

  下载Excel(start, end) {
    const app = getApp();
    const url = app.globalData.baseUrl + '/export/meals?start=' + encodeURIComponent(start) + '&end=' + encodeURIComponent(end);

    this.setData({ exporting: true });
    wx.showLoading({ title: '正在生成 Excel…', mask: true });
    wx.downloadFile({
      url,
      header: {
        'Authorization': app.globalData.token ? 'Bearer ' + app.globalData.token : ''
      },
      success: (res) => {
        wx.hideLoading();
        this.setData({ exporting: false });
        if (res.statusCode !== 200) {
          wx.showToast({ title: '所选范围没有记录，先记一餐再导出', icon: 'none' });
          return;
        }
        wx.openDocument({
          filePath: res.tempFilePath,
          fileType: 'xlsx',
          showMenu: true,   // 允许右上角转发 / 保存
          success: () => {},
          fail: () => wx.showToast({ title: '打开失败，请重试', icon: 'none' })
        });
      },
      fail: () => {
        wx.hideLoading();
        this.setData({ exporting: false });
        wx.showToast({ title: '网络异常，导出失败', icon: 'none' });
      }
    });
  }
});
