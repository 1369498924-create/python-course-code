const api = require('../../接口/接口请求.js');

Page({
  data: {
    mode: 'list',          // list / base / test / result
    isLoading: true,
    items: [],

    // 基础信息确认
    profileText: null,

    // 答题
    current: null,
    qi: 0,
    progress: 0,
    answers: {},
    selectedIndex: -1,
    submitting: false,

    // 结果
    result: null,
    history: [],
    showHistory: false
  },

  onShow() {
    if (this.data.mode === 'list') this.loadList();
  },

  onPullDownRefresh() {
    this.loadList().then(() => wx.stopPullDownRefresh());
  },

  loadList() {
    this.setData({ isLoading: true });
    return api.getAssessments().then(res => {
      this.setData({
        items: (res.data || res || []).map(a => ({
          ...a,
          peopleText: a.people > 0 ? `${a.people} 人已测` : '新上线',
          latestDate: a.latest ? a.latest.date : '',
          scoreText: a.latest ? String(a.latest.score) : ''
        })),
        mode: 'list',
        isLoading: false
      });
    }).catch(() => {
      this.setData({ isLoading: false });
    });
  },

  // 点「开始评测」：先看基础信息，再进答题
  startTest(e) {
    const key = e.currentTarget.dataset.key;
    this.pendingKey = key;
    wx.showLoading({ title: '加载中', mask: true });

    Promise.all([api.getAssessment(key), api.getProfile().catch(() => null)])
      .then(([defRes, profRes]) => {
        wx.hideLoading();
        const def = defRes.data || defRes;
        const p = (profRes && (profRes.data || profRes)) || {};
        this.setData({
          mode: 'base',
          profileText: {
            gender: p.gender === 'female' ? '女' : '男',
            height: p.height ? p.height + 'cm' : '未填',
            age: p.age ? p.age + '岁' : '未填',
            weight: p.weight ? p.weight + 'kg' : '未填',
            activity: { sedentary: '久坐少动', light: '轻度活动', moderate: '中度活动', active: '高强度活动' }[p.activity_level] || '未填',
            goal: { lose: '减重', maintain: '保持', gain: '增重' }[p.goal] || '未填',
            allergy: p.allergies || '无'
          },
          pendingDef: def
        });
      })
      .catch(() => {
        wx.hideLoading();
        wx.showToast({ title: '加载失败', icon: 'none' });
      });
  },

  editProfile() {
    // 「我的」是 tabBar 页面，只能 switchTab，navigateTo 会报错
    wx.switchTab({ url: '/页面/健康档案/健康档案' });
  },

  // 基础信息 → 第一题
  nextFromBase() {
    const def = this.data.pendingDef;
    if (!def) return;
    this.setData({
      mode: 'test',
      current: {
        ...def,
        questions: (def.questions || []).map(q => ({ ...q, selected: -1 }))
      },
      qi: 0,
      progress: Math.round(1 / def.questions.length * 100),
      answers: {},
      selectedIndex: -1,
      result: null,
      showHistory: false
    });
  },

  chooseOption(e) {
    const index = Number(e.currentTarget.dataset.index);
    const qid = this.data.current.questions[this.data.qi].id;
    const answers = Object.assign({}, this.data.answers, { [qid]: index });

    const questions = this.data.current.questions.map((q, i) =>
      i === this.data.qi ? { ...q, selected: index } : q
    );

    this.setData({
      answers,
      selectedIndex: index,
      current: { ...this.data.current, questions }
    });
  },

  prevQuestion() {
    if (this.data.qi === 0) {
      this.setData({ mode: 'base' });
      return;
    }
    const qi = this.data.qi - 1;
    this.setData({
      qi,
      selectedIndex: this.data.current.questions[qi].selected,
      progress: Math.round((qi + 1) / this.data.current.questions.length * 100)
    });
  },

  nextQuestion() {
    const q = this.data.current.questions[this.data.qi];
    if (q.selected < 0) {
      wx.showToast({ title: '这一题还没选', icon: 'none' });
      return;
    }
    const total = this.data.current.questions.length;
    if (this.data.qi >= total - 1) {
      this.submitTest();
      return;
    }
    const qi = this.data.qi + 1;
    this.setData({
      qi,
      selectedIndex: this.data.current.questions[qi].selected,
      progress: Math.round((qi + 1) / total * 100)
    });
  },

  submitTest() {
    const current = this.data.current;
    if (this.data.qi < current.questions.length - 1) {
      wx.showToast({ title: '还有题目没答', icon: 'none' });
      return;
    }

    this.setData({ submitting: true, progress: 100 });
    api.submitAssessment(current.key, { answers: this.data.answers }).then(res => {
      const d = res.data || res;
      this.setData({
        mode: 'result',
        submitting: false,
        result: {
          ...d,
          scoreText: String(d.score),
          type: d.score >= 85 ? 'great' : d.score >= 70 ? 'good' : d.score >= 60 ? 'fair' : 'poor'
        }
      }, () => {
        this.drawRadar(d.axes || []);
      });
    }).catch(err => {
      this.setData({ submitting: false });
      wx.showToast({
        title: (err && err.data && err.data.message) || '提交失败',
        icon: 'none'
      });
    });
  },

  /* ---------- 雷达图（五维） ---------- */
  drawRadar(axes) {
    if (!axes || !axes.length) return;
    const ctx = wx.createCanvasContext('radarCanvas', this);
    const w = 300, h = 300;
    const cx = w / 2, cy = h / 2 + 6, r = 92;
    const n = axes.length;
    const angle = i => -Math.PI / 2 + i * 2 * Math.PI / n;

    const point = (i, ratio) => ({
      x: cx + Math.cos(angle(i)) * r * ratio,
      y: cy + Math.sin(angle(i)) * r * ratio
    });

    // 网格：4 圈
    ctx.setLineWidth(1);
    ctx.setStrokeStyle('#e0e0e0');
    [0.25, 0.5, 0.75, 1].forEach(ratio => {
      ctx.beginPath();
      for (let i = 0; i < n; i++) {
        const p = point(i, ratio);
        if (i === 0) ctx.moveTo(p.x, p.y); else ctx.lineTo(p.x, p.y);
      }
      ctx.closePath();
      ctx.stroke();
    });

    // 轴线
    ctx.beginPath();
    for (let i = 0; i < n; i++) {
      const p = point(i, 1);
      ctx.moveTo(cx, cy);
      ctx.lineTo(p.x, p.y);
    }
    ctx.stroke();

    // 数据多边形
    ctx.beginPath();
    axes.forEach((a, i) => {
      const p = point(i, Math.max(a.score, 8) / 100);
      if (i === 0) ctx.moveTo(p.x, p.y); else ctx.lineTo(p.x, p.y);
    });
    ctx.closePath();
    ctx.setFillStyle('rgba(255, 183, 77, 0.45)');
    ctx.fill();
    ctx.setStrokeStyle('#ff9800');
    ctx.setLineWidth(2);
    ctx.stroke();

    // 顶点小圆点
    axes.forEach((a, i) => {
      const p = point(i, Math.max(a.score, 8) / 100);
      ctx.beginPath();
      ctx.arc(p.x, p.y, 3, 0, 2 * Math.PI);
      ctx.setFillStyle('#ff9800');
      ctx.fill();
    });

    // 维度名
    ctx.setFillStyle('#666');
    ctx.setFontSize(11);
    axes.forEach((a, i) => {
      const p = point(i, 1.22);
      const text = a.label;
      const offset = text.length * 5.5;
      ctx.fillText(text, p.x - offset, p.y + 4);
    });

    // 中心总分
    ctx.setFillStyle('#ff6d00');
    ctx.setFontSize(26);
    ctx.setTextAlign('center');
    ctx.fillText(String(this.data.result ? this.data.result.score : ''), cx, cy + 4);
    ctx.setFontSize(11);
    ctx.setFillStyle('#999');
    ctx.fillText('综合指数', cx, cy + 22);

    ctx.draw();
  },

  /* ---------- 历史 ---------- */
  viewHistory(e) {
    const key = (e && e.currentTarget && e.currentTarget.dataset.key)
      || (this.data.result && this.data.result.key)
      || (this.data.current && this.data.current.key);
    if (!key) return;
    api.getAssessmentHistory(key).then(res => {
      this.setData({
        history: (res.data || []).map(x => ({ ...x, scoreText: String(x.score) })),
        showHistory: true
      });
    }).catch(() => {
      wx.showToast({ title: '加载失败', icon: 'none' });
    });
  },

  closeHistory() {
    this.setData({ showHistory: false });
  },

  retest() {
    const key = (this.data.result && this.data.result.key) || (this.data.current && this.data.current.key);
    if (!key) return this.backToList();
    this.startTest({ currentTarget: { dataset: { key } } });
  },

  backToList() {
    this.setData({ mode: 'list', result: null, current: null, showHistory: false, qi: 0, answers: {} });
    this.loadList();
  },

  noop() {}
});
