// 【模块职责】职责：营养排行榜，分今日/历史/总榜看同学之间的摄入与坚持情况。
// 上游：首页“排行榜”入口。
// 下游：社区/打卡排行相关接口（读排行表，含打卡天数与徽章数）。
const api = require('../../接口/接口请求.js');

// 把后端返回的相对头像地址拼成完整地址；已经是 http 开头就直接用。
function fullUrl(url) {
  if (!url) return '';
  if (/^http/i.test(url)) return url;
  return getApp().globalData.baseUrl.replace(/\/api$/, '') + url;
}

// 今天的日期字符串（YYYY-MM-DD）。
function todayStr() {
  const d = new Date();
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return d.getFullYear() + '-' + m + '-' + day;
}

// 把日期缩成日期条上的短标签：今天显示“今天”，其他显示 8/2 这种月/日。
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

  // 进页面先把选中日期设为今天，避免 onShow 前模板取到空值。
  onLoad() {
    const today = todayStr();
    this.setData({ selectedDate: today });
  },

  // 每次显示都按今天重新拉榜，保证刚记完的饮食能算进今日榜。
  onShow() {
    this.load(todayStr());
  },

  // 拉日榜并同时拉最近 30 天有记录的日期：把今天补进日期条（今天还没数据也要能选回去），生成日期条后渲染榜单并更新标题。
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

  // 切到总榜：取最近 30 天累计榜，同样走 applyTab 渲染。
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

  // 按当前维度（热量缺口 / 蛋白 / 纤维等）从返回数据里取对应的 list 和 me，头像补全地址、昵称取首字做占位头像，并按日榜/总榜给不同的空状态文案。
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

  // 生成榜单标题和副标题：总榜说明统计口径（先取每天前 10 再汇总），日榜说明只看当天记录和有多少人有记录。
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

  // 切换榜单维度（热量 / 蛋白 / 碳水等），只换展示不重新请求。
  switchTab(e) {
    const tab = e.currentTarget.dataset.tab;
    if (tab === this.data.tab) return;
    this.applyTab(tab, this.data.data);
  },

  // 日榜和总榜之间切换：总榜调 loadTotal，日榜回到选中日期重新拉。
  switchScope(e) {
    const scope = e.currentTarget.dataset.scope;
    if (scope === this.data.scope) return;
    if (scope === 'total') {
      this.loadTotal();
    } else {
      this.load(this.data.selectedDate || todayStr());
    }
  },

  // 点日期条切到那一天的日榜。
  selectDate(e) {
    const date = e.currentTarget.dataset.date;
    if (!date || (this.data.scope === 'day' && date === this.data.selectedDate)) return;
    this.load(date);
  },

  // 切到社区 Tab，看同学们的分享。
  goCommunity() {
    wx.switchTab({ url: '/页面/营养社区/营养社区' });
  }
});
