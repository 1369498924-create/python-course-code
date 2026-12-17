// 【模块职责】职责：轻量选菜页，搜索并挑一道菜，通过 globalData 把菜品带回私信聊天页发送。
// 上游：私信聊天“发菜品”。
// 下游：菜品搜索接口（读菜品库）；回传靠 getApp().globalData.待发送菜品，由聊天页接手发送。
const api = require('../../接口/接口请求.js');

Page({
  data: {
    keyword: '',
    total: 0,
    visible: [],
    loading: true
  },

  // 进入选菜页先把菜品全量拉一次，供聊天发菜品消息时挑。
  onLoad() {
    this.loadDishes();
  },

  // scope=all 取全部菜品（这里不做健康过滤，聊天里可能要发任意一道菜），结果存在 this.allDishes，首屏只渲染前 80 条防止卡顿。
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

  // 输入即过滤：每敲一个字就在本地内存里筛，不额外请求接口。
  输入搜索(e) {
    const keyword = String(e.detail.value || '').trim();
    this.setData({ keyword });
    this.过滤(keyword);
  },

  // 点搜索按钮，用当前关键词再筛一次（兜底键盘回车等场景）。
  搜索() {
    this.过滤(this.data.keyword);
  },

  // 本地过滤核心：关键词为空回到前 80 条；否则按菜名或拼音包含匹配（中文和拼音都能搜），命中结果同样截前 80 条。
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

  // 选中一道菜后塞进 globalData.待发送菜品 再返回上一页，聊天页 onShow 会取走并作为一条菜品消息发出。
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
