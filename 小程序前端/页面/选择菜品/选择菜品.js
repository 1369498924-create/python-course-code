const api = require('../../接口/接口请求.js');

Page({
  data: {
    keyword: '',
    total: 0,
    visible: [],
    loading: true
  },

  onLoad() {
    this.loadDishes();
  },

  loadDishes() {
    this.setData({ loading: true });
    api.getDishes({ scope: 'all' }).then(res => {
      const list = Array.isArray(res.data) ? res.data : (res.dishes || []);
      this.allDishes = list;
      this.setData({
        total: list.length,
        visible: list.slice(0, 80),
        loading: false
      });
    }).catch(() => {
      this.allDishes = [];
      this.setData({ loading: false, total: 0, visible: [] });
    });
  },

  输入搜索(e) {
    const keyword = String(e.detail.value || '').trim();
    this.setData({ keyword });
    this.过滤(keyword);
  },

  搜索() {
    this.过滤(this.data.keyword);
  },

  过滤(keyword) {
    const 全部 = this.allDishes || [];
    const 关键词 = String(keyword || '').trim().toLowerCase();
    if (!关键词) {
      this.setData({ visible: 全部.slice(0, 80) });
      return;
    }
    const 结果 = 全部.filter(d => {
      const 名字 = String(d.name || '').toLowerCase();
      const 拼音 = String(d.pinyin || d.pinyinFull || '').toLowerCase();
      return 名字.indexOf(关键词) >= 0 || 拼音.indexOf(关键词) >= 0;
    });
    this.setData({ visible: 结果.slice(0, 80) });
  },

  选菜品(e) {
    const id = e.currentTarget.dataset.id;
    const dish = (this.allDishes || []).find(d => String(d.id) === String(id));
    if (!dish) {
      wx.showToast({ title: '没找到这道菜', icon: 'none' });
      return;
    }
    // 交回聊天页：聊天页 onShow 会读取并发送这条菜品消息
    getApp().globalData.待发送菜品 = dish;
    wx.navigateBack();
  }
});
