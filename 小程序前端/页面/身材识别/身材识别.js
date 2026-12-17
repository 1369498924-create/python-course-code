const api = require('../../接口/接口请求.js');

// 拍照识别的三步动作（小程序里按这个提示拍）
const actionSteps = [
  { title: '第 1 步 · 正面站立', tip: '手机放 1.5 米外，人站直、双脚与肩同宽，把全身拍进画面' },
  { title: '第 2 步 · 侧面站立', tip: '侧身站直，手臂自然下垂，拍全身侧面' },
  { title: '第 3 步 · 双臂平举', tip: '正面站好，双臂水平举到肩高，拍上半身' }
];

Page({
  data: {
    metabolism: { ready: false },
    shapeOptions: [],
    targetShapeOptions: [],
    actionSteps,
    currentShape: '',
    targetShape: '',
    currentBodyText: '',
    targetBodyText: '',
    step: 0,
    识别中: false,
    photosTaken: 0,
    recognitionResult: null,
    recognizing: false,
    saving: false,
    note: ''
  },

  onLoad() {
    this.loadOptions();
    this.loadMetabolism();
    // 已经存过的身材/目标身材先带出来
    api.getProfile().then(res => {
      const p = (res && (res.data || res)) || {};
      this.setData({
        currentShape: p.bodyShape || '',
        targetShape: p.targetShape || ''
      });
      this.刷新文字();
    }).catch(() => {});
  },

  loadOptions() {
    api.getShapeOptions().then(res => {
      const d = (res && (res.data || res)) || {};
      this.setData({
        shapeOptions: d.bodyShapes || [],
        targetShapeOptions: d.targetShapes || []
      });
      this.刷新文字();
    }).catch(() => {});
  },

  loadMetabolism() {
    api.getMetabolism().then(res => {
      const d = (res && (res.data || res)) || {};
      this.setData({ metabolism: d });
    }).catch(() => {});
  },

  刷新文字() {
    const 身 = (this.data.shapeOptions || []).find(x => x.key === this.data.currentShape);
    const 目 = (this.data.targetShapeOptions || []).find(x => x.key === this.data.targetShape);
    this.setData({
      currentBodyText: 身 ? 身.label : '',
      targetBodyText: 目 ? 目.label : ''
    });
  },

  // 手动选当前身材（不拍照也能用）
  选手动身材(e) {
    const key = e.currentTarget.dataset.key;
    this.setData({ currentShape: key, recognitionResult: null });
    this.刷新文字();
  },

  选目标身材(e) {
    this.setData({ targetShape: e.currentTarget.dataset.key });
    this.刷新文字();
  },

  // 开始拍照识别
  开始识别() {
    this.setData({ step: 0, photosTaken: 0, recognitionResult: null, recognizing: false });
  },

  拍这一步() {
    const step = this.data.step;
    if (step >= actionSteps.length) return;
    wx.chooseMedia({
      count: 1,
      mediaType: ['image'],
      sourceType: ['camera', 'album'],
      sizeType: ['compressed'],
      camera: 'back',
      success: res => {
        const filePath = res.tempFiles[0].tempFilePath;
        this.上传识别(filePath, step);
      }
    });
  },

  上传识别(filePath, step) {
    this.setData({ recognizing: true });
    wx.showLoading({ title: '识别中' });
    api.analyzeShape(filePath).then(r => {
      wx.hideLoading();
      const 结果 = r || {};
      if (结果.ok === false) {
        this.setData({ recognizing: false });
        wx.showToast({ title: 结果.message || '识别失败', icon: 'none' });
        return;
      }
      const 下一步 = step + 1;
      const 旧 = this.data.recognitionResult;
      // 只保留置信度更高的一次结果（三张照片里挑最清楚的那张）
      const 置信排序 = { '低': 0, '中': 1, '高': 2 };
      const 新置信 = (结果.shape && 结果.shape.confidence) || '低';
      const 保留新的 = !旧 || (结果.photoUsed && (置信排序[新置信] || 0) >= (置信排序[(旧.shape && 旧.shape.confidence) || '低'] || 0));
      const patch = {
        recognizing: false,
        photosTaken: this.data.photosTaken + 1,
        recognitionResult: 保留新的 ? 结果 : 旧,
        note: 结果.note || ''
      };
      // 只有轮廓比较清楚（中/高置信度）才自动替用户选上，避免乱填
      if (结果.shape && 结果.shape.key && 新置信 !== '低') {
        patch.currentShape = 结果.shape.key;
      }
      this.setData(patch, () => this.刷新文字());
      if (下一步 < actionSteps.length) {
        this.setData({ step: 下一步 });
      } else {
        wx.showToast({ title: '识别完成', icon: 'success' });
      }
    }).catch(() => {
      wx.hideLoading();
      this.setData({ recognizing: false });
      wx.showToast({ title: '识别失败，换张照片试试', icon: 'none' });
    });
  },

  保存() {
    if (!this.data.currentShape && !this.data.targetShape) {
      wx.showToast({ title: '先选一个身材', icon: 'none' });
      return;
    }
    this.setData({ saving: true });
    api.saveShape({
      bodyShape: this.data.currentShape || '',
      targetShape: this.data.targetShape || ''
    }).then(r => {
      this.setData({ saving: false });
      if (r && r.ok === false) {
        wx.showToast({ title: r.message || '保存失败', icon: 'none' });
        return;
      }
      wx.showToast({ title: '已保存', icon: 'success' });
      setTimeout(() => wx.navigateBack(), 800);
    }).catch(() => {
      this.setData({ saving: false });
      wx.showToast({ title: '保存失败', icon: 'none' });
    });
  }
});
