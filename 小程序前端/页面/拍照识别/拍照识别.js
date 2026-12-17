// 【模块职责】职责：拍照识别这一餐吃了什么，支持多菜重算营养、纠正菜名、扫包装食品条码，并把结果记进用餐记录。
// 上游：首页“拍照识别”快捷入口、饮食记录页的补录入口。
// 下游：recognizeImage（后端四级识别链路）、getRecognitionHistory / correctRecognition、getBarcode、addFavorite、createMeal（写用餐记录与明细）。
const api = require('../../接口/接口请求.js');
const util = require('../../功能实现/工具.js');

// 保留一位小数，营养数值统一用这个精度。
function round1(value) {
  return Math.round((Number(value) || 0) * 10) / 10;
}

// 菜品库营养按每 100 克记录，这里先换算成“这道菜实际多少克”，再算总营养
const 默认份克 = {
  面食: 100, 五谷: 200, 粥类: 300, 汤羹: 300, 肉蛋: 150,
  蔬果: 150, 水果: 150, 零食: 50, 甜品: 100, 饮品: 400, 泥糊: 150, 其他: 150
};

// 取这道菜“一份”是多少克：后端给了 servingsGrams 就用它，否则按菜品大类取默认值（汤 300g、面食 100g 等）。
function 取份克(dish) {
  const sent = Number(dish.servingGrams) || 0;
  if (sent > 0) return sent;
  return 默认份克[dish.kind] || 150;
}

// 按“份数 × 一份克重”重算这道菜的实际克重和全部营养：菜品库营养按每 100 克存，先换算克重再乘系数；点了“半只/一只”这类固定克重时用指定克重，普通加减份数则始终跟着份数走。
// 方法：每 100 克折算：克重 × 营养/100 × 份数，整禽类允许按“半只 500g / 一只 1000g”固定克重，普通菜始终跟份数走。
function recalcDish(dish) {
  const portion = Math.max(0.5, Math.min(10, Number(dish.portion) || 1));
  dish.portion = Math.round(portion * 10) / 10;
  const per100 = Number(dish.caloriesPer100g || dish.calories) || 0;
  const serving = 取份克(dish);
  // 点“半只/一只”时按指定克重算；普通加减份数时始终按“一份克重 × 份数”重算，避免克重不跟着变
  const grams = dish.customGrams
    ? (Number(dish.grams) || serving * dish.portion)
    : serving * dish.portion;
  dish.caloriesPer100g = per100;
  dish.servingGrams = serving;
  dish.grams = Math.round(Math.max(1, Math.min(3000, grams)));
  const factor = dish.grams / 100;
  dish.totalCalories = Math.round(per100 * factor);
  dish.totalProtein = round1((Number(dish.protein) || 0) * factor);
  dish.totalCarbs = round1((Number(dish.carbs) || 0) * factor);
  dish.totalFat = round1((Number(dish.fat) || 0) * factor);
  dish.totalFiber = round1((Number(dish.fiber) || 0) * factor);
  dish.totalSodium = round1((Number(dish.sodium) || 0) * factor);
  dish.totalVitaminA = round1((Number(dish.vitaminA) || 0) * factor);
  dish.totalVitaminC = round1((Number(dish.vitaminC) || 0) * factor);
  dish.totalCalcium = round1((Number(dish.calcium) || 0) * factor);
  dish.totalIron = round1((Number(dish.iron) || 0) * factor);
  dish.totalCholesterol = round1((Number(dish.cholesterol) || 0) * factor);
  dish.totalPotassium = round1((Number(dish.potassium) || 0) * factor);
  dish.totalMagnesium = round1((Number(dish.magnesium) || 0) * factor);
  dish.totalZinc = round1((Number(dish.zinc) || 0) * factor);
  dish.totalPhosphorus = round1((Number(dish.phosphorus) || 0) * factor);
  return dish;
}

// 汇总这一餐：总热量、蛋白、碳水、脂肪、纤维、钠，以及“营养靠估算的菜数”“库里没有的新菜数”。
// 方法：整餐汇总：九项营养素累加，同时统计“估算菜数”和“库里没有的新菜数”，给用户提示可信度。
function summarize(dishes) {
  return {
    totalCalories: Math.round(dishes.reduce((sum, d) => sum + (Number(d.totalCalories) || 0), 0)),
    totalProtein: round1(dishes.reduce((sum, d) => sum + (Number(d.totalProtein) || 0), 0)),
    totalCarbs: round1(dishes.reduce((sum, d) => sum + (Number(d.totalCarbs) || 0), 0)),
    totalFat: round1(dishes.reduce((sum, d) => sum + (Number(d.totalFat) || 0), 0)),
    totalFiber: round1(dishes.reduce((sum, d) => sum + (Number(d.totalFiber) || 0), 0)),
    totalSodium: round1(dishes.reduce((sum, d) => sum + (Number(d.totalSodium) || 0), 0)),
    estimatedCount: dishes.filter(d => d.estimated || d.isNewDish).length,
    newDishCount: dishes.filter(d => d.isNewDish).length
  };
}

Page({
  data: {
    imagePath: '',
    recognized: false,
    recognizing: false,
    dishes: [],
    mealType: 'lunch',
    mealDate: '',
    note: '',
    saving: false,
    totalCalories: 0,
    totalProtein: 0,
    totalCarbs: 0,
    totalFat: 0,
    totalFiber: 0,
    totalSodium: 0,
    estimatedCount: 0,
    newDishCount: 0,
    historyId: 0,
    history: [],
    showHistory: false,
    barcodeLoading: false
  },

  // 进页面把用餐日期默认成今天，并拉历史识别记录。
  onLoad() {
    this.setData({ mealDate: util.todayStr() });
    this.loadHistory();
  },

  // 拉最近 20 条识别历史，供“历史记录”弹层使用。
  loadHistory() {
    api.getRecognitionHistory(20).then(res => {
      this.setData({ history: (res && res.data) || [] });
    }).catch(() => {});
  },

  // 展开/收起历史记录弹层，展开时重新拉一次。
  toggleHistory() {
    this.setData({ showHistory: !this.data.showHistory }, () => {
      if (this.data.showHistory) this.loadHistory();
    });
  },

  // 把一条历史识别结果拉回当前编辑区：有营养明细就按原克重重算；老记录没明细就补一条零营养的占位菜并提示可手动调整。
  useHistory(e) {
    const id = Number(e.currentTarget.dataset.id);
    const item = this.data.history.find(x => Number(x.id) === id);
    if (!item) return;
    wx.showLoading({ title: '读取识别结果…' });
    const saved = (item.dishes || []).filter(d => d && d.name);
    let dishes;
    if (saved.length) {
      dishes = saved.map(d => recalcDish({
        ...d,
        customGrams: Number(d.grams) > 0,
        source: 'history',
        nutritionSource: d.nutritionSource || 'history',
        showDetail: false
      }));
    } else {
      dishes = this.data.dishes.slice();
      dishes.push(recalcDish({
        name: item.corrected_name || item.predicted_name || '历史识别菜品',
        calories: 0, protein: 0, carbs: 0, fat: 0, fiber: 0, sodium: 0,
        portion: 1, confidence: item.confidence || 0, source: 'history',
        nutritionSource: 'history', estimated: true, showDetail: false
      }));
    }
    wx.hideLoading();
    this.setData({
      dishes, recognized: true, showHistory: false,
      historyId: item.id,
      ...summarize(dishes)
    });
    if (!saved.length) {
      wx.showToast({ title: '这条旧记录没有营养明细，可手动调整', icon: 'none' });
    }
  },

  // 纠正菜名：弹窗让用户改名字，本地立刻改；如果这条来自识别历史，同时把更正和营养一起提交后端（用于沉淀成常用菜/纠正样本）。
  correctDish(e) {
    const index = Number(e.currentTarget.dataset.index);
    const dish = this.data.dishes[index];
    if (!dish) return;
    wx.showModal({
      title: '纠正菜名',
      editable: true,
      placeholderText: '这道菜实际叫什么？',
      content: dish.name || '',
      success: res => {
        if (!res.confirm) return;
        const name = (res.content || '').trim();
        if (!name) return;
        const dishes = this.data.dishes.slice();
        dishes[index].name = name;
        dishes[index].corrected = true;
        this.setData({ dishes });
        if (this.data.historyId) {
          api.correctRecognition(this.data.historyId, {
            name,
            nutrition: {
              calories: dish.calories, protein: dish.protein, carbs: dish.carbs,
              fat: dish.fat, fiber: dish.fiber, sodium: dish.sodium
            },
            saveFavorite: true
          }).then(() => wx.showToast({ title: '已更正并收藏', icon: 'none' }))
            .catch(() => wx.showToast({ title: '本地已更正，云端保存失败', icon: 'none' }));
        }
      }
    });
  },

  // 把这道菜存进“常用菜”，下次可直接选。
  saveFavorite(e) {
    const index = Number(e.currentTarget.dataset.index);
    const dish = this.data.dishes[index];
    if (!dish) return;
    api.addFavorite({
      dishName: dish.name,
      calories: dish.calories, protein: dish.protein, carbs: dish.carbs,
      fat: dish.fat, fiber: dish.fiber, sodium: dish.sodium,
      source: 'recognition'
    }).then(() => wx.showToast({ title: '已加入常用菜', icon: 'success' }))
      .catch(err => wx.showToast({ title: (err && err.message) || '保存失败', icon: 'none' }));
  },

  // 扫包装食品条码查营养：只取数字部分，按每 100g 加一条“包装食品”进当前餐，弹窗说明每 100g 热量蛋白并提示按实际克数调份量。
  scanBarcode() {
    if (this.data.barcodeLoading) return;
    wx.scanCode({
      onlyFromCamera: false,
      scanType: ['barCode'],
      success: scan => {
        const code = (scan.result || '').replace(/\D/g, '');
        if (!code) return;
        this.setData({ barcodeLoading: true });
        wx.showLoading({ title: '查询包装营养…' });
        api.getBarcode(code).then(res => {
          wx.hideLoading();
          this.setData({ barcodeLoading: false });
          const data = (res && res.data) || {};
          const n = data.nutrition || {};
          const dish = recalcDish({
            name: data.name || ('条码 ' + code),
            category: '包装食品', calories: n.calories || 0, protein: n.protein || 0,
            carbs: n.carbs || 0, fat: n.fat || 0, fiber: n.fiber || 0, sodium: n.sodium || 0,
            portion: 1, grams: 100, servingGrams: 100, kind: '包装食品',
            confidence: 100, source: 'barcode', nutritionSource: 'package',
            estimated: false, showDetail: false
          });
          const dishes = this.data.dishes.concat([dish]);
          this.setData({ dishes, recognized: true, ...summarize(dishes) });
          wx.showModal({
            title: data.name || '包装食品',
            content: '每 100g 约 ' + (n.calories || 0) + ' 千卡，蛋白 ' + (n.protein || 0) + 'g。可按实际吃的克数调整份量（1 份=100g）。',
            showCancel: false
          });
        }).catch(err => {
          wx.hideLoading();
          this.setData({ barcodeLoading: false });
          wx.showModal({
            title: '没有查到这件商品',
            content: (err && err.message) || '条码库暂未收录，可手动输入食品名和营养。',
            showCancel: false
          });
        });
      }
    });
  },

  // 选一张照片识别：超过 2MB 先压到质量 72 再上传，避免弱网上传超时和后端内存吃紧；压缩失败就用原图。
  // 方法：压缩上传：超过 2MB 先用 canvas 压到质量 72，弱网下减少上传超时与后端内存压力，压缩失败退回原图。
  chooseImage() {
    wx.chooseMedia({
      count: 1,
      mediaType: ['image'],
      sourceType: ['album', 'camera'],
      sizeType: ['compressed'],
      success: (res) => {
        const file = res.tempFiles[0];
        const tempFilePath = file.tempFilePath;
        // 手机原图常有 5–10MB，先压缩再上传，避免弱网下上传超时或后端内存吃紧
        if (file.size && file.size > 2 * 1024 * 1024 && wx.compressImage) {
          wx.compressImage({
            src: tempFilePath,
            quality: 72,
            success: (compressed) => {
              this.setData({ imagePath: compressed.tempFilePath });
              this.doRecognize(compressed.tempFilePath);
            },
            fail: () => {
              this.setData({ imagePath: tempFilePath });
              this.doRecognize(tempFilePath);
            }
          });
          return;
        }
        this.setData({ imagePath: tempFilePath });
        this.doRecognize(tempFilePath);
      }
    });
  },

  // 调识别接口：把返回的菜品逐条重算营养，并显示“AI 识别 · 耗时 · 平均置信度”，让用户看到模型真的跑过；没识别出菜品时提示换角度重拍。
  // 方法：识别结果重算：后端只给每 100 克基准，前端按份量重算实际营养，并展示耗时与平均置信度。
  doRecognize(filePath) {
    this.setData({ recognizing: true, recognized: false, dishes: [] });
    wx.showLoading({ title: '正在识别营养…', mask: true });

    api.recognizeImage(filePath).then(res => {
      wx.hideLoading();
      const raw = (res.dishes || res.data || []);
      const dishes = raw.map(d => recalcDish({
        ...d,
        nutritionSource: d.nutritionSource || (d.isNewDish ? 'llm' : 'database'),
        showDetail: false
      }));
      const summary = summarize(dishes);
      // 把“AI 真的跑过”这件事显示出来：用了多久、平均置信度多少
      const 秒 = res.elapsedMs ? (res.elapsedMs / 1000).toFixed(1) : '';
      const 平均置信 = dishes.length
        ? Math.round(dishes.reduce((s, x) => s + (x.confidence || 0), 0) / dishes.length)
        : 0;
      this.setData({
        dishes,
        recognized: true,
        recognizing: false,
        historyId: res.historyId || 0,
        aiBadge: 'AI 识别' + (秒 ? ' · ' + 秒 + ' 秒' : '') + (平均置信 ? ' · 置信度 ' + 平均置信 + '%' : ''),
        ...summary
      });
      if (dishes.length === 0) {
        wx.showToast({ title: '没识别出菜品，换个角度拍', icon: 'none' });
      } else if (summary.estimatedCount > 0) {
        wx.showToast({ title: '新菜营养为估算值', icon: 'none' });
      }
    }).catch((err) => {
      wx.hideLoading();
      this.setData({ recognizing: false });
      const msg = (err && err.data && (err.data.detail || err.data.message)) || err.message || '识别失败，请重试';
      wx.showModal({ title: '识别失败', content: msg, showCancel: false });
    });
  },

  // 加减份数（0.5–10 份），并切回“按份重算”模式。
  changePortion(e) {
    const index = Number(e.currentTarget.dataset.index);
    const delta = Number(e.currentTarget.dataset.delta) || 0;
    const dishes = this.data.dishes.slice();
    if (!dishes[index]) return;

    const current = Number(dishes[index].portion) || 1;
    const next = Math.round((current + delta) * 10) / 10;
    dishes[index].portion = Math.max(0.5, Math.min(10, next));
    dishes[index].customGrams = false;
    recalcDish(dishes[index]);
    this.setData({ dishes, ...summarize(dishes) });
  },

  // 白切鸡这类整禽：直接点“半只 / 一只”，按 500g / 1000g 估算
  applyPortionOption(e) {
    const index = Number(e.currentTarget.dataset.index);
    const grams = Number(e.currentTarget.dataset.grams) || 0;
    const dishes = this.data.dishes.slice();
    if (!dishes[index] || grams <= 0) return;
    const serving = 取份克(dishes[index]);
    dishes[index].grams = grams;
    dishes[index].customGrams = true;
    dishes[index].portion = Math.round((grams / serving) * 10) / 10;
    recalcDish(dishes[index]);
    this.setData({ dishes, ...summarize(dishes) });
  },

  // 展开/收起单道菜的营养明细。
  toggleDetail(e) {
    const index = Number(e.currentTarget.dataset.index);
    const dishes = this.data.dishes.slice();
    if (!dishes[index]) return;
    dishes[index].showDetail = !dishes[index].showDetail;
    this.setData({ dishes });
  },

  // 切换这餐是早餐/午餐/晚餐/加餐。
  onMealTypeChange(e) {
    this.setData({ mealType: e.currentTarget.dataset.type });
  },

  // 把当前这餐写进用餐记录：逐项带上菜名、份数、克重和十七项营养，成功后清空页面并切回首页（首页进度条会立刻反映）。
  saveMeal() {
    if (this.data.dishes.length === 0) {
      wx.showToast({ title: '请先识别菜品', icon: 'none' });
      return;
    }
    this.setData({ saving: true });
    const totalCalories = this.data.dishes.reduce((s, d) => s + d.totalCalories, 0);

    api.createMeal({
      mealType: this.data.mealType,
      mealDate: this.data.mealDate,
      note: this.data.note,
      items: this.data.dishes.map(d => ({
        dishName: d.name,
        portion: d.portion,
        grams: d.grams,
        calories: d.calories,
        protein: d.protein || 0,
        carbs: d.carbs || 0,
        fat: d.fat || 0,
        fiber: d.fiber || 0,
        vitaminA: d.vitaminA || 0,
        vitaminC: d.vitaminC || 0,
        calcium: d.calcium || 0,
        iron: d.iron || 0,
        sodium: d.sodium || 0,
        price: d.price || 0,
        cholesterol: d.cholesterol || 0,
        potassium: d.potassium || 0,
        magnesium: d.magnesium || 0,
        zinc: d.zinc || 0,
        phosphorus: d.phosphorus || 0
      })),
      totalCalories
    }).then(() => {
      wx.showToast({ title: '记录成功', icon: 'success' });
      setTimeout(() => {
        this.setData({
          imagePath: '', recognized: false, dishes: [], note: '', saving: false
        });
        wx.switchTab({ url: '/页面/营养首页/营养首页' });
      }, 1000);
    }).catch(() => {
      this.setData({ saving: false });
    });
  },

  // 备注输入同步。
  onNoteInput(e) {
    this.setData({ note: e.detail.value });
  }
});
