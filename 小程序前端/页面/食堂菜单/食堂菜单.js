// 【模块职责】职责：菜品库检索页，按种类/营养标签/特殊人群/价格/过敏原/关键词筛选，并支持把菜直接加进早午晚餐。
// 上游：底部导航第 2 个 Tab、首页快捷入口、推荐页“去食堂看看”。
// 下游：getDishMeta（筛选字典）、getDishes（分页与 facet 计数）、getDishThumbs（缩略图）、suggestDishes（联想）、getBudgetSummary、getMeals/createMeal（今日三餐累计与加菜）。
const api = require('../../接口/接口请求.js');
const haptic = require('../../功能实现/轻震动.js');

const PAGE_SIZE = 10;        // 展开后每页 10 道
const COLLAPSED_SIZE = 5;    // 收起时先展示 5 道
let suggestTimer = null;

// 后端给的是 /static/... 相对地址；小程序图片需要完整 http 地址
function 图片全地址(path) {
  if (!path) return '';
  if (/^https?:\/\//.test(path)) return path;
  const base = (getApp().globalData.baseUrl || '').replace(/\/api\/?$/, '');
  return base + (path.charAt(0) === '/' ? path : '/' + path);
}


// 价格区间按食堂常见价位分：1-4、5-7、8-10、11-13、14-16、17 以上
const PRICE_RANGES = [
  { label: '全部', min: null, max: null },
  { label: '1-4元', min: 1, max: 4 },
  { label: '5-7元', min: 5, max: 7 },
  { label: '8-10元', min: 8, max: 10 },
  { label: '11-13元', min: 11, max: 13 },
  { label: '14-16元', min: 14, max: 16 },
  { label: '17元以上', min: 17, max: 999 }
];

// 判断价格是否落在某个区间里（“全部”区间恒成立）。
function priceHit(price, range) {
  const p = Number(price) || 0;
  if (range.min === null) return true;
  return p >= range.min && p <= range.max;
}

Page({
  data: {
    kinds: [],          // 种类：泥糊/五谷/面食/粥类/汤羹/肉蛋/蔬果/零食
    tags: [],           // 关键营养素
    specialTags: [],    // 特殊人群：清真/低糖/痛风友好/术后清淡...
    allergens: [],      // 过敏原：花生/海鲜/麸质/蛋/奶...
    currentKind: '全部',
    currentTag: '全部',
    currentSpecial: '全部',
    currentPrice: '全部',
    priceRanges: [],
    excludeAllergens: [],
    total: 0,

    // 菜品全量列表只放在页面实例上，不放进 data：
    // 878 道菜一旦 setData 会接近 1MB，手机端容易触发 setData 体积上限。
    dishes: [],
    expanded: false,
    page: 1,
    pageSize: PAGE_SIZE,
    collapsedSize: COLLAPSED_SIZE,
    totalPages: 1,
    totalFiltered: 0,
    totalAll: 0,
    canExpand: false,
    hiddenCount: 0,
    filters: [],
    hasRestrictions: false,
    profileApplied: false,
    scope: 'safe',

    // 搜索：输入时只联想，点“搜索”才真正查
    inputKeyword: '',
    keyword: '',
    suggestions: [],

    expandedId: null,
    isLoading: true,
    budget: null,
    mealSummary: {
      breakfast: { count: 0, calories: 0, protein: 0, carbs: 0, fat: 0, fiber: 0, price: 0 },
      lunch: { count: 0, calories: 0, protein: 0, carbs: 0, fat: 0, fiber: 0, price: 0 },
      dinner: { count: 0, calories: 0, protein: 0, carbs: 0, fat: 0, fiber: 0, price: 0 }
    },
    mealDetails: { breakfast: [], lunch: [], dinner: [] },
    mealDetailOpen: false,
    mealDetailType: '',
    mealDetailTitle: '',
    mealDetailSummary: { calories: 0, protein: 0, price: 0 },
    mealDetailList: []
  },

  // 每次进页面先同步恢复上次“避开过敏原”的选择（否则列表会先闪一下未过滤结果），再并行拉分类字典、菜品、预算、今日三餐。
  onShow() {
    // 先同步恢复上次「避开过敏原」的选择，否则首次列表会先闪一下未过滤结果
    const saved = wx.getStorageSync('excludeAllergens') || [];
    this.setData({ excludeAllergens: saved });
    this.loadMeta();
    this.loadDishes();
    this.loadBudget();
    this.loadDailyMeals();
  },

  // 今日早/午/晚已记录的营养和价钱，方便加菜后立刻看到累计
  loadDailyMeals() {
    const d = new Date();
    const date = d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
    api.getMeals({ date }).then(res => {
      const list = (res && res.data) || [];
      const empty = () => ({ count: 0, calories: 0, protein: 0, carbs: 0, fat: 0, fiber: 0, price: 0 });
      const summary = { breakfast: empty(), lunch: empty(), dinner: empty() };
      const details = { breakfast: [], lunch: [], dinner: [] };
      list.forEach(r => {
        const key = r.mealType || 'lunch';
        if (!summary[key]) return;
        summary[key].count += 1;
        summary[key].calories += Number(r.totalCalories) || 0;
        summary[key].protein += Number(r.totalProtein) || 0;
        summary[key].carbs += Number(r.totalCarbs) || 0;
        summary[key].fat += Number(r.totalFat) || 0;
        summary[key].fiber += Number(r.totalFiber) || 0;
        summary[key].price += Number(r.totalPrice) || 0;

        // 这一餐具体加了哪些菜：逐道摊开，早餐点开就能看到自己放进去的菜品
        const items = (r.items && r.items.length) ? r.items : [{
          dishName: r.note || '手动记录的一餐',
          portion: 1,
          calories: r.totalCalories,
          protein: r.totalProtein,
          carbs: r.totalCarbs,
          fat: r.totalFat,
          fiber: r.totalFiber,
          sodium: r.totalSodium
        }];
        const n = v => Number(v) || 0;
        items.forEach((i, idx) => {
          details[key].push({
            key: key + '-' + r.id + '-' + idx,
            name: i.dishName || i.name || '未命名菜品',
            emoji: i.emoji || ({ breakfast: '🌅', lunch: '☀️', dinner: '🌙' }[key] || '🍽️'),
            portion: n(i.portion) || 1,
            calories: Math.round(n(i.calories)),
            protein: Math.round(n(i.protein) * 10) / 10,
            carbs: Math.round(n(i.carbs) * 10) / 10,
            fat: Math.round(n(i.fat) * 10) / 10,
            fiber: Math.round(n(i.fiber) * 10) / 10,
            sodium: Math.round(n(i.sodium)),
            note: r.note || ''
          });
        });
      });
      Object.keys(summary).forEach(k => {
        summary[k].calories = Math.round(summary[k].calories);
        ['protein', 'carbs', 'fat', 'fiber'].forEach(f => {
          summary[k][f] = Math.round(summary[k][f] * 10) / 10;
        });
        summary[k].price = Math.round(summary[k].price * 10) / 10;
      });
      this.setData({ mealSummary: summary, mealDetails: details });
    }).catch(() => {});
  },

  // 点早餐 / 午餐 / 晚餐，展开这一餐已经放进去的菜品
  打开餐次明细(e) {
    const type = e.currentTarget.dataset.type || '';
    if (!type) return;
    const title = { breakfast: '早餐', lunch: '午餐', dinner: '晚餐' }[type] || '这一餐';
    const list = (this.data.mealDetails && this.data.mealDetails[type]) || [];
    haptic.light();
    const tabbar = this.getTabBar && this.getTabBar();
    if (tabbar) tabbar.setData({ hidden: true });
    this.setData({
      mealDetailOpen: true,
      mealDetailType: type,
      mealDetailTitle: title,
      mealDetailSummary: this.data.mealSummary[type] || { calories: 0, protein: 0, price: 0 },
      mealDetailList: list
    });
  },

  // 关闭餐次弹层并恢复底部导航。
  关闭餐次明细() {
    const tabbar = this.getTabBar && this.getTabBar();
    if (tabbar) tabbar.setData({ hidden: false });
    this.setData({ mealDetailOpen: false });
  },

  // 离开页面时恢复底部导航（防止弹层没关就切走导致导航一直隐藏）。
  onHide() {
    const tabbar = this.getTabBar && this.getTabBar();
    if (tabbar) tabbar.setData({ hidden: false });
  },

  // 弹层遮罩上的空函数，吞掉点击和滚动。
  餐次弹层占位() {},

  // 菜单里直接加一道菜到早/午/晚，后端按份量累加营养与价格
  // 方法：单飞锁：seasonAdding 置位期间拒绝重复点击，防止一次点击写进两条用餐记录。
  addDishToMeal(e) {
    const id = String(e.currentTarget.dataset.id || '');
    const type = e.currentTarget.dataset.type || '';
    const dish = (this.全部菜品 || []).find(x => String(x.id) === id);
    if (!dish || !type) return;
    if (this.addingDish) return;
    this.addingDish = true;
    const n = v => Number(v) || 0;
    const mealName = { breakfast: '早餐', lunch: '午餐', dinner: '晚餐' }[type] || '这一餐';
    const item = {
      dishName: dish.name,
      portion: 1,
      grams: n(dish.servingGrams) || 150,
      calories: n(dish.calories),
      protein: n(dish.protein),
      carbs: n(dish.carbs),
      fat: n(dish.fat),
      fiber: n(dish.fiber),
      vitaminA: n(dish.vitaminA),
      vitaminC: n(dish.vitaminC),
      calcium: n(dish.calcium),
      iron: n(dish.iron),
      sodium: n(dish.sodium),
      price: n(dish.price)
    };
    api.createMeal({ mealType: type, note: '菜单加菜', items: [item] }).then(() => {
      this.addingDish = false;
      this.loadDailyMeals();
      wx.showModal({
        title: '已加入' + mealName,
        content: dish.name + '（约' + item.grams + 'g）\n本份热量 ' + Math.round(item.calories * item.grams / 100) + ' 千卡 · 蛋白 ' + (item.protein * item.grams / 100).toFixed(1) + 'g · 价格 ¥' + item.price.toFixed(1),
        showCancel: false,
        confirmText: '知道了'
      });
    }).catch(err => {
      this.addingDish = false;
      wx.showToast({ title: (err && err.message) || '加菜失败', icon: 'none' });
    });
  },

  // 读午餐预算概览，页面顶部显示今天还剩多少额度。
  loadBudget() {
    api.getBudgetSummary('lunch').then(res => {
      const d = (res && res.data) || res || {};
      this.setData({ budget: d });
    }).catch(() => {});
  },

  // 去饮食预算页。
  goBudget() {
    wx.navigateTo({ url: '/页面/饮食预算/饮食预算' });
  },

  // 分类口径从后端拿，以后加种类只改后端配置
  loadMeta() {
    api.getDishMeta().then(res => {
      const d = res.data || res;
      const exclude = this.data.excludeAllergens.length
        ? this.data.excludeAllergens
        : (wx.getStorageSync('excludeAllergens') || []);
      // loadMeta 与 loadDishes 并行，后者带 facet 计数；
      // 如果 meta 晚到，不能把已经筛选后的计数覆盖回全量。
      const 保留 = (旧, 新) => (旧 && 旧.length ? 旧 : (新 || []));
      const 过敏原 = (d.allergens || []).map(a => {
        const 旧 = (this.data.allergens || []).find(x => x.key === a.key);
        return {
          ...a,
          count: 旧 ? 旧.count : a.count,
          selected: exclude.indexOf(a.key) >= 0
        };
      });
      this.setData({
        kinds: 保留(this.data.kinds, d.kinds),
        tags: 保留(this.data.tags, d.tags),
        specialTags: 保留(this.data.specialTags, d.specialTags),
        allergens: (this.data.allergens && this.data.allergens.length) ? 过敏原 : (d.allergens || []).map(a => ({
          ...a,
          selected: exclude.indexOf(a.key) >= 0
        })),
        excludeAllergens: exclude,
        total: d.total || this.data.total || 0
      });
    }).catch(() => {});
  },

  // 按当前全部筛选条件拉菜品：带上范围、排序、分页、价格区间、种类、营养标签、特殊人群、排除过敏原、搜索词；用请求序号丢弃过期响应，并把返回的分面计数（各筛选项还剩多少道）刷到界面上；收起时 5 道、展开后每页 10 道。
  // 方法：防串页：每次请求自增序号，回来时序号不是最新的就丢弃；筛选条件拼成一个请求，后端顺带返回各筛选项的剩余数量（facet 计数）。
  loadDishes() {
    this.setData({ isLoading: true });
    const size = this.data.expanded ? PAGE_SIZE : COLLAPSED_SIZE;
    const range = PRICE_RANGES.find(r => r.label === this.data.currentPrice) || PRICE_RANGES[0];
    const params = {
      scope: this.data.scope,
      sort: 'price',
      page: this.data.page,
      pageSize: size
    };
    if (range.min !== null) {
      params.minPrice = range.min;
      params.maxPrice = range.max;
    }
    if (this.data.currentKind !== '全部') params.kind = this.data.currentKind;
    if (this.data.currentTag !== '全部') params.tag = this.data.currentTag;
    if (this.data.currentSpecial !== '全部') params.specialTag = this.data.currentSpecial;
    if (this.data.excludeAllergens.length) params.excludeAllergen = this.data.excludeAllergens.join(',');
    if (this.data.keyword) params.keyword = this.data.keyword;

    const 序号 = (this._请求序号 || 0) + 1;
    this._请求序号 = 序号;
    api.getDishes(params).then(res => {
      if (序号 !== this._请求序号) return;
      const list = Array.isArray(res.data) ? res.data : (res.dishes || []);
      const meta = res.meta || {};
      const mapped = list.map(d => ({
        ...d,
        imageFull: 图片全地址(d.imageUrl),
        imageData: '',
        tagsText: (d.nutriTags || []).join(' · '),
        allergenText: (d.allergens || []).join(' · '),
        specialText: (d.specialTags || []).slice(0, 4).join(' · ')
      }));
      this.全部菜品 = mapped;
      const totalFiltered = Number(meta.total) || mapped.length;
      const totalPages = Math.max(1, Math.ceil(totalFiltered / size));
      const page = Math.min(Math.max(1, meta.page || this.data.page || 1), totalPages);
      const counts = meta.priceCounts || [];
      const facets = meta.facets || {};
      const mergeCount = (oldList, nextList) => {
        const map = {};
        (nextList || []).forEach(x => { map[String(x.key)] = Number(x.count) || 0; });
        return (oldList || []).map(x => ({
          ...x,
          // 必须用当前接口返回的 facet 覆盖；缺少的项说明已没有可选菜品，显示 0 而不是旧值
          count: Object.prototype.hasOwnProperty.call(map, String(x.key))
            ? map[String(x.key)]
            : 0
        }));
      };
      const priceRanges = PRICE_RANGES.map(r => {
        if (r.min === null) return { ...r, count: Number(meta.totalAll) || totalFiltered };
        const hit = counts.find(c => c.label === r.label);
        return { ...r, count: hit ? Number(hit.count) || 0 : 0 };
      });
      this.setData({
        hiddenCount: meta.hiddenCount || 0,
        filters: meta.filters || [],
        hasRestrictions: !!meta.hasRestrictions,
        profileApplied: !!meta.profileApplied,
        priceRanges,
        kinds: mergeCount(this.data.kinds, facets.kinds),
        tags: mergeCount(this.data.tags, facets.tags),
        specialTags: mergeCount(this.data.specialTags, facets.specialTags),
        allergens: mergeCount(this.data.allergens, facets.allergens),
        totalFiltered,
        totalAll: Number(meta.totalAll) || totalFiltered,
        totalPages,
        page,
        dishes: mapped,
        canExpand: totalFiltered > COLLAPSED_SIZE,
        isLoading: false
      }, () => {
        this.加载缩略图();
        if (this._筛选提示) {
          this._筛选提示 = false;
          wx.showToast({
            title: totalFiltered ? `已筛出 ${totalFiltered} 道菜` : '当前条件没有菜品',
            icon: 'none',
            duration: 1200
          });
        }
      });
    }).catch(() => {
      if (序号 === this._请求序号) this.setData({ isLoading: false });
    });
  },

  // 手机端对 http 图片有域名校验，可能整张图不显示；这里向后端拿 180px 小图的数据，
  // 只取当前页面 5~10 道，既绕开域名限制，也不会一次传 878 张大图。
  // 方法：base64 兜底：只给当前页 5–10 道菜取 180px 数据流小图，既避开域名校验，也不会一次拉 800 多张图。
  加载缩略图() {
    const ids = (this.data.dishes || []).map(d => Number(d.id)).filter(Boolean);
    if (!ids.length) return;
    const 序号 = (this._缩略图序号 || 0) + 1;
    this._缩略图序号 = 序号;
    api.getDishThumbs(ids).then(res => {
      if (序号 !== this._缩略图序号) return;
      const 映射 = (res && res.data) || {};
      const dishes = (this.data.dishes || []).map(d => {
        const data = 映射[String(d.id)];
        return data ? { ...d, imageData: data } : d;
      });
      this.setData({ dishes });
    }).catch(() => {});
  },

  // 点种类筛选（再点一次取消），回到第一页并重新请求。
  onKindTap(e) {
    const kind = e.currentTarget.dataset.kind;
    this._筛选提示 = true;
    this.setData({
      currentKind: this.data.currentKind === kind ? '全部' : kind,
      page: 1,
      expanded: false
    }, () => this.loadDishes());
  },

  // 点营养标签筛选（再点一次取消）。
  onTagTap(e) {
    const tag = e.currentTarget.dataset.tag;
    this._筛选提示 = true;
    this.setData({
      currentTag: this.data.currentTag === tag ? '全部' : tag,
      page: 1,
      expanded: false
    }, () => this.loadDishes());
  },

  // 点特殊人群筛选（清真/低糖/痛风友好等），再点一次取消。
  onSpecialTap(e) {
    const tag = e.currentTarget.dataset.tag;
    this._筛选提示 = true;
    this.setData({
      currentSpecial: this.data.currentSpecial === tag ? '全部' : tag,
      page: 1,
      expanded: false
    }, () => this.loadDishes());
  },

  // 点价格区间筛选，再点一次回到“全部”。
  onPriceTap(e) {
    const label = e.currentTarget.dataset.label;
    const next = label === this.data.currentPrice ? '全部' : label;
    this._筛选提示 = true;
    this.setData({ currentPrice: next, page: 1, expanded: false }, () => this.loadDishes());
  },

  // 勾选要避开的过敏原：选择写本地缓存（下次进来仍生效），并同步到界面上的勾选态。
  onAllergenTap(e) {
    const key = e.currentTarget.dataset.key;
    const selected = this.data.excludeAllergens.indexOf(key) >= 0;
    const next = selected
      ? this.data.excludeAllergens.filter(x => x !== key)
      : this.data.excludeAllergens.concat(key);
    wx.setStorageSync('excludeAllergens', next);
    this._筛选提示 = true;
    this.setData({
      excludeAllergens: next,
      allergens: this.data.allergens.map(a => ({
        ...a,
        selected: next.indexOf(a.key) >= 0
      })),
      page: 1,
      expanded: false
    }, () => this.loadDishes());
  },

  // 只看适合我 / 全部菜品
  onScopeTap(e) {
    const scope = e.currentTarget.dataset.scope;
    if (scope === this.data.scope) return;
    this._筛选提示 = true;
    this.setData({ scope, page: 1, expanded: false }, () => this.loadDishes());
  },

  // 输入时只请求联想词，不立刻搜索
  // 方法：防抖联想：输入 280ms 后才请求联想词，删空时同步清掉已生效关键词并刷新列表，避免停在旧结果。
  onSearchInput(e) {
    const value = e.detail.value;
    const q = (value || '').trim();
    const hadKeyword = !!this.data.keyword;
    this.setData({ inputKeyword: value });
    if (suggestTimer) clearTimeout(suggestTimer);
    // 把输入框删空时，同步清掉已生效的搜索词，否则列表会一直停在旧搜索结果
    if (!q) {
      this.setData({
        inputKeyword: value,
        suggestions: [],
        keyword: '',
        page: 1,
        expanded: false
      }, () => {
        if (hadKeyword) this.loadDishes();
      });
      return;
    }
    suggestTimer = setTimeout(() => {
      api.suggestDishes(q).then(res => {
        const list = (res && res.data) || [];
        this.setData({ suggestions: list.slice(0, 8) });
      }).catch(() => this.setData({ suggestions: [] }));
    }, 280);
  },

  // 搜索框右侧的 ×：清空输入和已生效的筛选词
  clearSearch() {
    if (suggestTimer) clearTimeout(suggestTimer);
    this._筛选提示 = true;
    this.setData({
      inputKeyword: '',
      keyword: '',
      suggestions: [],
      page: 1,
      expanded: false
    }, () => this.loadDishes());
  },

  // 点搜索按钮 / 键盘回车才真正过滤
  onSearchTap() {
    if (suggestTimer) clearTimeout(suggestTimer);
    const q = (this.data.inputKeyword || '').trim();
    this._筛选提示 = true;
    this.setData({ keyword: q, suggestions: [], page: 1, expanded: false }, () => this.loadDishes());
  },

  // 键盘回车等同点搜索。
  onSearchConfirm() {
    this.onSearchTap();
  },

  // 点联想词：把词填进输入框并立即搜索。
  onSuggestionTap(e) {
    const name = e.currentTarget.dataset.name;
    if (suggestTimer) clearTimeout(suggestTimer);
    this._筛选提示 = true;
    this.setData({
      inputKeyword: name,
      keyword: name,
      suggestions: [],
      page: 1,
      expanded: false
    });
    this.loadDishes();
  },

  // 展开成每页 10 道的完整列表，并滚到菜品区。
  expandList() {
    this.setData({ expanded: true, page: 1 });
    this.loadDishes();
    this.scrollToDishList();
  },

  // 收起成只显示 5 道。
  collapseList() {
    this.setData({ expanded: false, page: 1 });
    this.loadDishes();
    this.scrollToDishList();
  },

  // 翻页：到首页/末页就不再翻，翻完滚回菜品区顶部。
  changePage(e) {
    const dir = e.currentTarget.dataset.dir;
    const page = this.data.page;
    const totalPages = this.data.totalPages;
    if (dir === 'prev' && page <= 1) return;
    if (dir === 'next' && page >= totalPages) return;
    const next = dir === 'prev' ? page - 1 : page + 1;
    this.setData({ page: next });
    this.loadDishes();
    this.scrollToDishList();
  },

  // 滚动到菜品列表区。
  scrollToDishList() {
    wx.pageScrollTo({ selector: '#dishList', duration: 260 });
  },

  // 一键重置所有筛选（种类/标签/特殊人群/价格/过敏原/搜索词/范围）并清掉本地的过敏原记忆。
  resetFilter() {
    wx.removeStorageSync('excludeAllergens');
    this._筛选提示 = true;
    this.setData({
      currentKind: '全部',
      currentTag: '全部',
      currentSpecial: '全部',
      currentPrice: '全部',
      excludeAllergens: [],
      allergens: this.data.allergens.map(a => ({ ...a, selected: false })),
      inputKeyword: '',
      keyword: '',
      suggestions: [],
      scope: 'safe',
      page: 1,
      expanded: false
    }, () => this.loadDishes());
  },

  // 展开/收起某道菜的营养详情。
  toggleExpand(e) {
    const id = e.currentTarget.dataset.id;
    this.setData({ expandedId: this.data.expandedId === id ? null : id });
  },

  // 网络图加载失败时隐藏缩略图，避免卡片出现破图
  onDishImageError(e) {
    const id = String(e.currentTarget.dataset.id);
    const 更新 = list => (list || []).map(d => String(d.id) === id ? { ...d, imageFull: '' } : d);
    this.全部菜品 = 更新(this.全部菜品);
    this.setData({ dishes: 更新(this.data.dishes) });
  },

  // 去“提交菜品”页给菜品库补菜。
  goSubmitDish() {
    wx.navigateTo({ url: '/页面/提交菜品/提交菜品' });
  }

});
