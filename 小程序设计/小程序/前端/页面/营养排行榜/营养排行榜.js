const api = require('../../接口/接口请求.js');

function fullUrl(url) {
  if (!url) return '';
  if (/^http/i.test(url)) return url;
  return getApp().globalData.baseUrl.replace(/\/api$/, '') + url;
}

function todayStr() {
  const d = new Date();
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return d.getFullYear() + '-' + m + '-' + day;
}

function shortLabel(date, today) {
  if (date === today) return '今天';
  return date.slice(5, 7).replace(/0/, '') + '/' + date.slice(8, 10).replace(/0/, '');
}

Page({
  data: {
    tab: 'calorieGap',
    scope: 'day',
    selectedDate: '',
    dateChips: [],
    data: null,
    list: [],
    me: null,
    isLoading: true,
    tip: '',
    rankTitle: '今日营养排行榜',
    rankSub: '',
    emptyText: '今天还没有同学上榜，先记一餐吧',
    totalDays: 30
  },

  onLoad() {
    const today = todayStr();
    this.setData({ selectedDate: today });
  },

  onShow() {
    this.load(todayStr());
  },

  load(date) {
    const today = todayStr();
    this.setData({
      isLoading: true,
      scope: 'day',
      selectedDate: date || today
    });
    Promise.all([
      api.getNutritionRank({ date: date || today }),
      api.getNutritionRankHistory(30)
    ]).then(([rankRes, historyRes]) => {
      const d = (rankRes && rankRes.data) || rankRes || {};
      const h = (historyRes && historyRes.data) || historyRes || {};
      const dates = (h.list || []).slice();
      if (!dates.some(x => x.date === today)) {
        dates.unshift({ date: today, people: 0, records: 0 });
      }
      const dateChips = dates.map(x => ({
        ...x,
        short: shortLabel(x.date, today),
        isToday: x.date === today,
        isSelected: x.date === (date || today)
      }));
      this.setData({
        dateChips,
        totalDays: dates.length
      });
      this.setData({ data: d, isLoading: false });
      this.applyTab(this.data.tab, d);
      this.updateMeta('day', d, dateChips);
    }).catch(() => {
      this.setData({ isLoading: false });
      wx.showToast({ title: '排行榜加载失败', icon: 'none' });
    });
  },

  loadTotal() {
    this.setData({ isLoading: true, scope: 'total' });
    api.getNutritionRankTotal(30).then(res => {
      const d = (res && res.data) || res || {};
      this.setData({ data: d, isLoading: false });
      this.applyTab(this.data.tab, d);
      this.updateMeta('total', d, this.data.dateChips);
    }).catch(() => {
      this.setData({ isLoading: false });
      wx.showToast({ title: '总榜加载失败', icon: 'none' });
    });
  },

  applyTab(tab, data) {
    const d = data || this.data.data || {};
    const block = d[tab] || { list: [], me: null };
    const list = (block.list || []).map(x => ({
      ...x,
      avatar: fullUrl(x.avatar),
      initial: (x.nickname || '同')[0]
    }));
    this.setData({
      tab,
      list,
      me: block.me || null,
      tip: (d.tips && d.tips[tab]) || '',
      emptyText: this.data.scope === 'total'
        ? '总榜还没有数据，等几天积累日榜后再来'
        : (d.isToday ? '今天还没有同学上榜，先记一餐吧' : '这一天还没有同学上榜')
    });
  },

  updateMeta(scope, d, chips) {
    if (scope === 'total') {
      const from = d.dateFrom ? d.dateFrom.slice(5).replace('-', '/') : '';
      const to = d.dateTo ? d.dateTo.slice(5).replace('-', '/') : '';
      this.setData({
        rankTitle: '总排行榜',
        rankSub: d.days
          ? '先取每个日榜前 10，再把上榜记录汇总排前 10 · ' + from + ' → ' + to
          : '先取每天日榜前 10，再汇总排总榜前 10'
      });
      return;
    }
    const date = d.date || this.data.selectedDate;
    const chip = (chips || []).find(x => x.date === date);
    this.setData({
      rankTitle: date === todayStr() ? '今日营养排行榜' : date.slice(5).replace('-', '/') + ' 营养日榜',
      rankSub: '只统计 ' + date + ' 当天的饮食记录 · ' + (d.people || 0) + ' 位同学有记录' + (chip ? '' : '')
    });
  },

  switchTab(e) {
    const tab = e.currentTarget.dataset.tab;
    if (tab === this.data.tab) return;
    this.applyTab(tab, this.data.data);
  },

  switchScope(e) {
    const scope = e.currentTarget.dataset.scope;
    if (scope === this.data.scope) return;
    if (scope === 'total') {
      this.loadTotal();
    } else {
      this.load(this.data.selectedDate || todayStr());
    }
  },

  selectDate(e) {
    const date = e.currentTarget.dataset.date;
    if (!date || (this.data.scope === 'day' && date === this.data.selectedDate)) return;
    this.load(date);
  },

  goCommunity() {
    wx.switchTab({ url: '/页面/营养社区/营养社区' });
  }
});
