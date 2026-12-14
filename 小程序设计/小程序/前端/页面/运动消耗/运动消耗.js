const api = require('../../接口/接口请求.js');

Page({
  data: {
    isLoading: true,

    intakeText: '0',
    targetText: '0',
    burnedText: '0',
    netText: '0',
    statusText: '',
    statusTip: '',
    statusType: 'ok',

    groups: [],            // 运动方案：有氧 / 自重 / 负重
    settingGroups: [],     // 参数区：按分组渲染
    savingSettings: false,

    logList: [],
    totalBurnedText: '0'
  },

  onShow() {
    this.loadData();
  },

  onPullDownRefresh() {
    this.loadData().then(() => wx.stopPullDownRefresh());
  },

  loadData() {
    this.setData({ isLoading: true });
    return api.getExerciseOverview().then(res => {
      this.applyOverview(res.data || res);
    }).catch(() => {
      this.setData({ isLoading: false });
    });
  },

  applyOverview(d) {
    if (!d) {
      this.setData({ isLoading: false });
      return;
    }

    let statusText = '', statusTip = '', statusType = 'ok';
    if (d.surplus > 0) {
      statusType = 'over';
      statusText = `超出目标 ${d.surplus} 千卡`;
      statusTip = '下面任意一种运动都能把超出的部分消耗掉，选你方便的';
    } else if (d.remaining > 0) {
      statusType = 'spare';
      statusText = `还有 ${d.remaining} 千卡额度`;
      statusTip = '今天还没吃够，运动的话可以提前留出额度';
    } else {
      statusText = '刚好达标';
      statusTip = '摄入和目标持平，保持住';
    }

    const surplus = Number(d.surplus) || 0;

    const groups = (d.groups || []).map(g => ({
      name: g.name,
      plans: (g.plans || []).map(p => this.decoratePlan(p, surplus))
    }));

    const settingGroups = (d.settingGroups || []).map(g => ({
      name: g.name,
      fields: (g.fields || []).map(f => ({
        ...f,
        valueText: String(f.value)
      }))
    }));

    const logs = (d.logs || []).map(l => ({
      id: l.id,
      typeName: l.typeName,
      detail: l.detail,
      caloriesText: l.caloriesText
    }));

    this.setData({
      isLoading: false,
      intakeText: String(d.intake),
      targetText: String(d.calorieTarget),
      burnedText: String(d.burned),
      netText: String(d.netCalories),
      totalBurnedText: String(d.burned),
      statusText, statusTip, statusType,
      groups,
      settingGroups,
      logList: logs
    });
  },

  decoratePlan(p, surplus) {
    const needed = Number(p.unitsNeeded) || 0;
    const perUnit = Number(p.kcalPerUnit) || 0;
    const session = Number(p.sessionKcal) || 0;
    const defaultAmount = Number(p.defaultAmount) || 20;
    const minutesNeeded = Number(p.minutesNeeded) || 0;

    const unitLabel = p.mode === 'time' ? '分钟' : (p.mode === 'reps' ? '个' : '组');
    const perText = `${perUnit} 千卡/${unitLabel}`;

    let resultText;
    if (surplus > 0 && needed > 0) {
      if (p.mode === 'reps') {
        resultText = `需要 ${needed} 个，约 ${minutesNeeded} 分钟`;
        if (needed > 200) resultText += '，建议分多次做';
      } else if (p.mode === 'time') {
        resultText = `需要 ${needed} 分钟`;
        if (needed > 180) resultText += `（约 ${Math.round(needed / 60 * 10) / 10} 小时），建议分多次`;
      } else {
        resultText = `需要 ${needed} 组`;
        if (needed > 30) resultText += '，建议分多天或换有氧';
      }
    } else {
      resultText = `${defaultAmount} ${unitLabel}约消耗 ${session} 千卡`;
    }

    // 输入框默认值限幅，避免把“2050 个”直接填进去
    let inputDefault = needed > 0 ? needed : defaultAmount;
    if (p.mode === 'time' && inputDefault > 120) inputDefault = 30;
    if (p.mode === 'reps' && inputDefault > 100) inputDefault = 30;
    if (p.mode === 'weights' && inputDefault > 20) inputDefault = 5;

    return {
      key: p.key,
      name: p.name,
      icon: p.icon,
      badge: p.badge || '',
      mode: p.mode,
      unitLabel,
      perText,
      resultText,
      inputValue: String(inputDefault)
    };
  },

  /* ---------- 参数编辑（动态字段） ---------- */
  onSettingInput(e) {
    const gi = Number(e.currentTarget.dataset.gi);
    const fi = Number(e.currentTarget.dataset.fi);
    const value = e.detail.value;

    const settingGroups = this.data.settingGroups.map((g, i) => {
      if (i !== gi) return g;
      return {
        name: g.name,
        fields: g.fields.map((f, j) => j === fi ? { ...f, valueText: value } : f)
      };
    });
    this.setData({ settingGroups });
  },

  saveSettings() {
    // 把页面上的所有强度字段收集起来
    const payload = {};
    this.data.settingGroups.forEach(g => {
      g.fields.forEach(f => {
        const n = Number(f.valueText);
        if (!isFinite(n) || n <= 0) {
          payload[f.field] = f.value;
        } else if (n < f.min || n > f.max) {
          payload[f.field] = Math.min(Math.max(n, f.min), f.max);
          wx.showToast({ title: `${f.label}已调整到 ${payload[f.field]}`, icon: 'none' });
        } else {
          payload[f.field] = n;
        }
      });
    });

    this.setData({ savingSettings: true });
    api.saveExerciseSettings(payload).then(res => {
      wx.showToast({ title: '参数已保存', icon: 'success' });
      this.applyOverview(res.data || res);
      this.setData({ savingSettings: false });
    }).catch(() => {
      this.setData({ savingSettings: false });
      wx.showToast({ title: '保存失败', icon: 'none' });
    });
  },

  /* ---------- 记录运动 ---------- */
  onAmountInput(e) {
    const key = e.currentTarget.dataset.key;
    const value = e.detail.value;
    const groups = this.data.groups.map(g => ({
      name: g.name,
      plans: g.plans.map(p => p.key === key ? { ...p, inputValue: value } : p)
    }));
    this.setData({ groups });
  },

  record(e) {
    const key = e.currentTarget.dataset.key;
    let amount = 0;
    this.data.groups.forEach(g => {
      g.plans.forEach(p => {
        if (p.key === key) amount = Number(p.inputValue) || 0;
      });
    });

    if (amount <= 0) {
      wx.showToast({ title: '请填写做的量', icon: 'none' });
      return;
    }

    api.addExerciseLog({ type: key, amount }).then(res => {
      wx.showToast({ title: res.message || '已记录', icon: 'none' });
      this.applyOverview(res.data || res);
    }).catch(err => {
      wx.showToast({ title: (err && err.data && err.data.message) || '记录失败', icon: 'none' });
    });
  },

  deleteLog(e) {
    const id = e.currentTarget.dataset.id;
    wx.showModal({
      title: '删除这条运动记录？',
      content: '删除后今日消耗会相应减少',
      success: (r) => {
        if (!r.confirm) return;
        api.deleteExerciseLog(id).then(res => {
          this.applyOverview(res.data || res);
          wx.showToast({ title: '已删除', icon: 'none' });
        }).catch(() => {
          wx.showToast({ title: '删除失败', icon: 'none' });
        });
      }
    });
  }
});
