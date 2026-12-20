# 见引资料准入清单使用说明

## 先核对一页

打开「见引-资料准入清单.html」，选罗技 M650。这个品牌目前只有一页，适合第一次练习。先确认型号、地区、版本和 SKU，再确认有权许可的人及对应的页面范围。对方没有明确答复时，勾选「暂缓跟进此页」。不要先下载网页全文。

1. 指定一名同学管理主草稿，分配负责人代号和下一步。每次关闭前点「导出草稿」，确认下载完成，下次用「载入草稿」续做。多份草稿不会自动合并。不要写个人信息。
2. 点「打印本商家核对单」准备讨论。逐页问清研究用途、采集方式、全文留存、模型服务、目标页改编和展示范围。允许内部研究不代表允许公开传播。纸质单和草稿只记待办，不能导入为许可。
3. 资料保管人核对真实凭据、适用页面、有效期和撤回要求。只有范围明确后，才按许可处理相应材料。事实核对另外使用[资料收集与授权核对单](evidence_request.md)中的双人复核流程。餐饮可从团队有权使用的营业时间表和一个周末营业问题开始，单独记录来源和生效日期。

无线鼠标候选中，雷柏 7 页、绿联 3 页、罗技 1 页，双飞燕暂无候选页。11 页均缺 SKU，45 条事实待审。不要直接把有链接的三家定为核心商家，也不要将餐饮资料计入鼠标样本。实验计划需要 3 家同业商家、9 个目标页、36 个背景页、18 道开发题及 30 道独立留出题。

## 在完整仓库复算

在仓库根目录运行。生成位置为 `.local/goal/review/见引-资料准入清单.html`。生成器只接受锁定的候选批次，不会覆盖内容不同的文件。若批次变化，保留旧版及对应草稿，由维护人复核输入和展示字段后发布新版。

```powershell
$python = 'apps/api/.venv/Scripts/python.exe'
& $python -I -B -X utf8 -S apps/api/scripts/check_rights.py --worksheet
& $python -I -B -X utf8 -S apps/api/scripts/check_rights.py --check
```

## 保管人检查私有元数据

仅对获准处理的目录运行。按[导入规范](../../research/reports/intake_engineering.md)准备 merchants、products、documents、facts、queries_dev、provenance、competition 七张 JSONL 表和 permissions.jsonl。可用 `--config` 指定实验配置。保持凭据、全文、盲题与元数据分开，不要把原件嵌入这些表。

```powershell
& $python -I -B -X utf8 -S apps/api/scripts/check_rights.py --bundle research/local/intake
```

| 返回值 | 如何处理 |
|---|---|
| 0 | 本次元数据规则未发现缺口。仍须单独核验凭据、快照、事实和独立封存条件。 |
| 1 | 按 pages 中从 1 开始的 documents 非空记录序号核对，另看 issues 中整批问题。一页可能有多项缺口。 |
| 2 | 先检查文件路径、格式、空编号、重复编号和配置，再运行。 |

缺台账会逐页提示 `missing_permission_row`。遇到 `permission_scope` 时核对整批版本、用途、采集方式与审核记录。遇到 `document_product_region` 时核对产品所属商家和地区。遇到 `snapshot_not_bound` 时核对来源记录与全文摘要格式。切勿为通过检查自行修改批准状态。

预检不打开凭据文件、全文快照或留出题文件，不核验签署人身份，不生成回答。终端只输出记录位置、固定原因和汇总，不输出正文或凭据内容。正式导入仍需逐份验证文件及审核记录。
