const api = require('../../接口/接口请求.js');
const app = getApp();

// 后端地址会在启动探测后变化，必须每次动态读取，不能在页面加载时就定死
function host() {
  return (app.globalData.baseUrl || '').replace(/\/api\/?$/, '');
}

const STATUS_TEXT = {
  pending: '待审核',
  approved: '已通过',
  rejected: '已驳回'
};

const KIND_BY_CATEGORY = {
  '荤菜': '肉蛋',
  '素菜': '蔬果',
  '主食': '五谷',
  '汤品': '汤羹',
  '小吃': '零食'
};

const TAG_OPTIONS = ['高蛋白', '低脂', '高纤维', '低糖', '低钠'];
const ALLERGEN_OPTIONS = ['花生', '海鲜', '麸质', '蛋', '奶', '大豆'];
const SPECIAL_OPTIONS = ['清真', '低糖', '痛风友好', '术后清淡', '素食'];

function optionList(items) {
  return items.map(key => ({ key, selected: false }));
}

Page({
  data: {
    categories: ['荤菜', '素菜', '主食', '汤品', '小吃'],
    categoryIndex: 1,
    tagOptions: optionList(TAG_OPTIONS),
    allergenOptions: optionList(ALLERGEN_OPTIONS),
    specialOptions: optionList(SPECIAL_OPTIONS),
    showAdvanced: false,
    imageLocal: '',
    uploading: false,
    form: {
      name: '',
      category: '素菜',
      canteen: '一食堂',
      price: '',
      calories: '',
      protein: '',
      carbs: '',
      fat: '',
      fiber: '',
      sodium: '',
      image_url: '',
      vitamin_a: '',
      vitamin_c: '',
      calcium: '',
      iron: '',
      cholesterol: '',
      potassium: '',
      magnesium: '',
      zinc: '',
      phosphorus: '',
      tags: [],
      allergens: [],
      special_tags: [],
      note: ''
    },
    submitting: false,
    history: [],
    loadingHistory: false
  },

  onShow() {
    this.loadMine();
  },

  loadMine() {
    if (!app.globalData.token) return;
    this.setData({ loadingHistory: true });
    api.getMyDishSubmissions().then(res => {
      const list = (res && res.data) || [];
      this.setData({
        history: list.slice(0, 10).map(item => ({
          ...item,
          statusText: STATUS_TEXT[item.status] || '待审核',
          createdText: (item.createdAt || '').replace('T', ' ').slice(0, 16),
          imageSrc: item.imageUrl ? (item.imageUrl.indexOf('http') === 0 ? item.imageUrl : host() + item.imageUrl) : ''
        })),
        loadingHistory: false
      });
    }).catch(() => {
      this.setData({ loadingHistory: false });
    });
  },

  onHistoryImageError(e) {
    const id = Number(e.currentTarget.dataset.id);
    const history = (this.data.history || []).map(x => x.id === id ? { ...x, imageSrc: '' } : x);
    this.setData({ history });
  },

  onInput(e) {
    const field = e.currentTarget.dataset.field;
    this.setData({ ['form.' + field]: e.detail.value });
  },

  // 备注单独处理：textarea 的 dataset 在部分基础库上不稳定，避免写不进 form.note
  输入备注(e) {
    this.setData({ 'form.note': e.detail.value || '' });
  },

  // 手机键盘或原生 textarea 偶发不弹起时的兜底入口
  编辑备注() {
    wx.showModal({
      title: '填写备注',
      editable: true,
      placeholderText: '例如：在二食堂 3 号窗口，偏甜，里面有花生',
      content: this.data.form.note || '',
      success: res => {
        if (!res.confirm) return;
        this.setData({ 'form.note': String(res.content || '').slice(0, 500) });
      }
    });
  },

  onCategory(e) {
    const index = Number(e.detail.value) || 0;
    this.setData({
      categoryIndex: index,
      'form.category': this.data.categories[index]
    });
  },

  toggleAdvanced() {
    this.setData({ showAdvanced: !this.data.showAdvanced });
  },

  chooseImage() {
    wx.chooseMedia({
      count: 1,
      mediaType: ['image'],
      sourceType: ['album', 'camera'],
      sizeType: ['compressed'],
      success: res => {
        const file = res.tempFiles && res.tempFiles[0];
        if (!file || !file.tempFilePath) return;
        this.setData({ imageLocal: file.tempFilePath });
        this.uploadImage(file.tempFilePath);
      }
    });
  },

  uploadImage(filePath) {
    this.setData({ uploading: true });
    api.uploadCommunityImage(filePath).then(res => {
      const url = (res && res.url) || '';
      this.setData({
        uploading: false,
        'form.image_url': url,
        // 手机端用本地临时路径预览，避免 http 图片域名被拦后看起来“没上传成功”
        imageLocal: this.data.imageLocal || (url ? host() + url : '')
      });
      if (url) wx.showToast({ title: '图片已上传', icon: 'success' });
    }).catch(error => {
      this.setData({ uploading: false });
      wx.showToast({ title: (error && error.message) || '图片上传失败', icon: 'none' });
    });
  },

  removeImage() {
    this.setData({ imageLocal: '', 'form.image_url': '' });
  },

  resubmit(e) {
    const id = Number(e.currentTarget.dataset.id);
    const item = this.data.history.filter(x => x.id === id)[0];
    if (!item) return;
    const imageUrl = item.imageUrl || '';
    const categoryIndex = this.data.categories.indexOf(item.category);
    this.setData({
      categoryIndex: categoryIndex >= 0 ? categoryIndex : 0,
      'form.name': item.name || '',
      'form.category': item.category || '素菜',
      'form.canteen': item.canteen || '一食堂',
      'form.price': item.price || '',
      'form.calories': item.calories || '',
      'form.protein': item.protein || '',
      'form.carbs': item.carbs || '',
      'form.fat': item.fat || '',
      'form.fiber': item.fiber || '',
      'form.sodium': item.sodium || '',
      'form.image_url': imageUrl,
      imageLocal: imageUrl ? (imageUrl.indexOf('http') === 0 ? imageUrl : host() + imageUrl) : '',
      'form.tags': item.tags || [],
      'form.allergens': item.allergens || [],
      'form.special_tags': item.specialTags || [],
      'form.note': item.note || '',
      'form.vitamin_a': item.vitaminA || '',
      'form.vitamin_c': item.vitaminC || '',
      'form.calcium': item.calcium || '',
      'form.iron': item.iron || '',
      'form.cholesterol': item.cholesterol || '',
      'form.potassium': item.potassium || '',
      'form.magnesium': item.magnesium || '',
      'form.zinc': item.zinc || '',
      'form.phosphorus': item.phosphorus || ''
    }, () => {
      this.refreshOptions();
      wx.pageScrollTo({ scrollTop: 0, duration: 200 });
      wx.showToast({ title: '已填入原提交，修改后重新提交', icon: 'none' });
    });
  },

  refreshOptions() {
    const form = this.data.form;
    this.setData({
      tagOptions: TAG_OPTIONS.map(key => ({ key, selected: form.tags.indexOf(key) >= 0 })),
      allergenOptions: ALLERGEN_OPTIONS.map(key => ({ key, selected: form.allergens.indexOf(key) >= 0 })),
      specialOptions: SPECIAL_OPTIONS.map(key => ({ key, selected: form.special_tags.indexOf(key) >= 0 }))
    });
  },

  toggleTag(e) {
    const group = e.currentTarget.dataset.group;
    const key = e.currentTarget.dataset.key;
    const current = (this.data.form[group] || []).slice();
    const at = current.indexOf(key);
    if (at >= 0) current.splice(at, 1); else current.push(key);
    this.setData({ ['form.' + group]: current }, () => this.refreshOptions());
  },

  submit() {
    if (!app.globalData.token) {
      wx.showToast({ title: '请先登录', icon: 'none' });
      setTimeout(() => wx.navigateTo({ url: '/页面/登录/登录' }), 600);
      return;
    }
    if (this.data.uploading) {
      wx.showToast({ title: '图片还在上传，请稍等', icon: 'none' });
      return;
    }
    const form = this.data.form;
    const name = (form.name || '').trim();
    if (!name) {
      wx.showToast({ title: '请填写菜名', icon: 'none' });
      return;
    }
    if (this.data.imageLocal && !form.image_url) {
      wx.showToast({ title: '图片未上传成功，请重试或移除图片', icon: 'none' });
      return;
    }

    const numberFields = [
      'price', 'calories', 'protein', 'carbs', 'fat', 'fiber', 'sodium',
      'vitamin_a', 'vitamin_c', 'calcium', 'iron', 'cholesterol',
      'potassium', 'magnesium', 'zinc', 'phosphorus'
    ];
    for (const key of numberFields) {
      const value = form[key];
      if (value !== '' && (isNaN(Number(value)) || Number(value) < 0)) {
        wx.showToast({ title: '营养和价格要填数字', icon: 'none' });
        return;
      }
    }

    const payload = {
      name,
      category: form.category,
      kind: KIND_BY_CATEGORY[form.category] || '',
      canteen: (form.canteen || '').trim() || '一食堂',
      note: (form.note || '').trim(),
      image_url: form.image_url || '',
      price: Number(form.price) || 0,
      calories: Number(form.calories) || 0,
      protein: Number(form.protein) || 0,
      carbs: Number(form.carbs) || 0,
      fat: Number(form.fat) || 0,
      fiber: Number(form.fiber) || 0,
      sodium: Number(form.sodium) || 0,
      vitamin_a: Number(form.vitamin_a) || 0,
      vitamin_c: Number(form.vitamin_c) || 0,
      calcium: Number(form.calcium) || 0,
      iron: Number(form.iron) || 0,
      cholesterol: Number(form.cholesterol) || 0,
      potassium: Number(form.potassium) || 0,
      magnesium: Number(form.magnesium) || 0,
      zinc: Number(form.zinc) || 0,
      phosphorus: Number(form.phosphorus) || 0,
      tags: form.tags,
      allergens: form.allergens,
      special_tags: form.special_tags
    };

    this.setData({ submitting: true });
    api.submitDish(payload).then(() => {
      this.setData({
        submitting: false,
        imageLocal: '',
        'form.name': '',
        'form.price': '',
        'form.calories': '',
        'form.protein': '',
        'form.carbs': '',
        'form.fat': '',
        'form.fiber': '',
        'form.sodium': '',
        'form.image_url': '',
        'form.vitamin_a': '',
        'form.vitamin_c': '',
        'form.calcium': '',
        'form.iron': '',
        'form.cholesterol': '',
        'form.potassium': '',
        'form.magnesium': '',
        'form.zinc': '',
        'form.phosphorus': '',
        'form.tags': [],
        'form.allergens': [],
        'form.special_tags': [],
        'form.note': ''
      }, () => this.refreshOptions());
      wx.showToast({ title: '已提交，等待审核', icon: 'success' });
      this.loadMine();
    }).catch(error => {
      this.setData({ submitting: false });
      wx.showToast({ title: error.message || '提交失败', icon: 'none' });
    });
  }
});
