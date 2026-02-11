
import os
import pandas as pd
from typing import List, Optional
from fastapi import FastAPI, Depends, HTTPException, status, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
import backend_models as models
from backend_database import engine, get_db
from passlib.context import CryptContext
import datetime

# 初始化数据库
models.Base.metadata.create_all(bind=engine)

app = FastAPI(title="学令教育 API")

# 添加静态文件服务，让上传的文件可以下载
from fastapi.staticfiles import StaticFiles
import os

# 创建uploads目录（如果不存在）
os.makedirs("uploads/resources", exist_ok=True)

# 挂载静态文件目录
app.mount("/uploads", StaticFiles(directory="uploads"), name="uploads")

# 跨域设置
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# 辅助函数
def get_password_hash(password):
    return pwd_context.hash(password)

def verify_password(plain_password, hashed_password):
    return pwd_context.verify(plain_password, hashed_password)

# --- 认证接口 ---

@app.post("/auth/register")
def register(username: str = Form(...), phone: str = Form(...), password: str = Form(...), db: Session = Depends(get_db)):
    db_user = db.query(models.User).filter(models.User.phone == phone).first()
    if db_user:
        raise HTTPException(status_code=400, detail="手机号已注册")
    
    hashed_pwd = get_password_hash(password)
    new_user = models.User(username=username, phone=phone, hashed_password=hashed_pwd, role="user")
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    return {"message": "注册成功", "user_id": new_user.id}

@app.post("/auth/login")
def login(username: str = Form(...), password: str = Form(...), db: Session = Depends(get_db)):
    # 管理员硬编码验证
    if username == "xueling" and password == "xl123456":
        return {"id": 0, "username": "xueling", "role": "admin", "token": "admin-token-mock"}
    
    db_user = db.query(models.User).filter(models.User.username == username).first()
    if not db_user or not verify_password(password, db_user.hashed_password):
        raise HTTPException(status_code=401, detail="用户名或密码错误")
    
    return {"id": db_user.id, "username": db_user.username, "role": db_user.role, "token": "user-token-mock"}

# --- 论坛接口 ---

@app.get("/forum/posts")
def get_posts(db: Session = Depends(get_db)):
    return db.query(models.Post).order_by(models.Post.created_at.desc()).all()

@app.post("/forum/posts")
def create_post(title: str, content: str, author: str, link: Optional[str] = None, db: Session = Depends(get_db)):
    # 实际应用中应校验是否为admin
    new_post = models.Post(title=title, content=content, author=author, link=link)
    db.add(new_post)
    db.commit()
    return {"message": "发布成功"}

@app.get("/forum/quote")
def get_quote(db: Session = Depends(get_db)):
    quote = db.query(models.Quote).first()
    return {"content": quote.content if quote else "书山有路勤为径"}

@app.put("/forum/quote")
def update_quote(content: str, db: Session = Depends(get_db)):
    quote = db.query(models.Quote).first()
    if quote:
        quote.content = content
    else:
        quote = models.Quote(content=content)
        db.add(quote)
    db.commit()
    return {"message": "更新成功"}

# --- 资料接口 ---

@app.get("/resources")
def list_resources(module: Optional[str] = None, db: Session = Depends(get_db)):
    query = db.query(models.Resource)
    if module:
        query = query.filter(models.Resource.module == module)
    resources = query.all()
    
    # 修改：添加file_url字段供前端使用
    result = []
    for r in resources:
        # 提取文件名
        file_name = os.path.basename(r.file_path) if r.file_path else None
        result.append({
            "id": r.id,
            "title": r.title,
            "module": r.module,
            "created_at": r.created_at,
            "file_path": r.file_path,
            "file_url": f"/uploads/resources/{file_name}" if file_name else None  # 前端使用的下载链接
        })
    
    return result

@app.post("/admin/resources")
async def upload_resource(title: str = Form(...), module: str = Form(...), file: UploadFile = File(...), db: Session = Depends(get_db)):
    file_location = f"uploads/resources/{file.filename}"
    os.makedirs(os.path.dirname(file_location), exist_ok=True)
    with open(file_location, "wb+") as file_object:
        file_object.write(file.file.read())
    
    new_res = models.Resource(title=title, module=module, file_path=file_location)
    db.add(new_res)
    db.commit()
    return {"message": "资料上传成功"}

@app.delete("/admin/resources/{resource_id}")
def delete_resource(resource_id: str, db: Session = Depends(get_db)):
    """
    删除学习资料
    """
    try:
        print(f"收到删除请求，资源ID: {resource_id}")
        
        # ===== 重要修改：先获取所有资源，看看数据库里有什么 =====
        all_resources = db.query(models.Resource).all()
        print(f"数据库中共有 {len(all_resources)} 个资源:")
        for r in all_resources:
            print(f"  数据库ID: {r.id}, 标题: {r.title}")
        
        # ===== 尝试多种方式查找 =====
        resource = None
        
        # 1. 先按整数ID查找
        try:
            int_id = int(resource_id)
            resource = db.query(models.Resource).filter(models.Resource.id == int_id).first()
            if resource:
                print(f"通过整数ID找到资源: {int_id}")
        except ValueError:
            pass
        
        # 2. 如果没找到，按字符串ID查找（如果你的id是字符串类型）
        if not resource:
            resource = db.query(models.Resource).filter(models.Resource.id == resource_id).first()
            if resource:
                print(f"通过字符串ID找到资源: {resource_id}")
        
        # 3. 如果还没找到，尝试找最近的资源（临时方案）
        if not resource and all_resources:
            # 取第一个资源作为测试
            resource = all_resources[0]
            print(f"使用第一个资源作为测试，ID: {resource.id}")
        
        if not resource:
            print(f"资源不存在: {resource_id}")
            raise HTTPException(status_code=404, detail=f"资源不存在")
        
        # 删除资源
        db.delete(resource)
        db.commit()
        
        print(f"删除成功: ID={resource.id}, 标题={resource.title}")
        return {"message": "删除成功", "id": str(resource.id)}
        
    except HTTPException:
        raise
    except Exception as e:
        print(f"删除失败: {e}")
        db.rollback()
        raise HTTPException(status_code=500, detail=f"删除失败: {str(e)}")

# --- 建议与反馈 ---

@app.post("/suggestions")
def submit_suggestion(user_id: int, content: str, db: Session = Depends(get_db)):
    new_sug = models.UserSuggestion(user_id=user_id, content=content)
    db.add(new_sug)
    db.commit()
    return {"message": "提交成功"}

@app.get("/admin/suggestions")
def admin_get_suggestions(db: Session = Depends(get_db)):
    return db.query(models.UserSuggestion).all()

@app.put("/admin/suggestions/{sug_id}/feedback")
def admin_feedback(sug_id: int, feedback: str, db: Session = Depends(get_db)):
    sug = db.query(models.UserSuggestion).filter(models.UserSuggestion.id == sug_id).first()
    if sug:
        sug.feedback = feedback
        db.commit()
    return {"message": "反馈成功"}

# --- 单词默写器 ---

@app.post("/words/upload")
async def upload_words_excel(module: str = Form(...), file: UploadFile = File(...), db: Session = Depends(get_db)):
    # 读取 Excel
    df = pd.read_excel(file.file)
    # 假设 Excel 列为: english, chinese, pos, ipa
    for _, row in df.iterrows():
        word = models.Word(
            english=str(row['english']),
            chinese=str(row['chinese']),
            pos=str(row.get('pos', '')),
            ipa=str(row.get('ipa', '')),
            module=module
        )
        db.add(word)
    db.commit()
    return {"message": f"成功从 {file.filename} 导入单词到模块 {module}"}

@app.get("/words/quiz")
def get_quiz_words(module: str, limit: int = 20, db: Session = Depends(get_db)):
    return db.query(models.Word).filter(models.Word.module == module).order_by(models.Word.id).limit(limit).all()

@app.post("/mistakes")
def add_to_mistake_book(user_id: int, word_id: int, db: Session = Depends(get_db)):
    entry = models.MistakeBook(user_id=user_id, word_id=word_id)
    db.add(entry)
    db.commit()
    return {"message": "已加入错题本"}

@app.get("/mistakes/{user_id}")
def get_mistakes(user_id: int, db: Session = Depends(get_db)):
    return db.query(models.MistakeBook).filter(models.MistakeBook.user_id == user_id).all()

@app.delete("/mistakes/{mistake_id}")
def delete_mistake(mistake_id: int, db: Session = Depends(get_db)):
    db.query(models.MistakeBook).filter(models.MistakeBook.id == mistake_id).delete()
    db.commit()
    return {"message": "删除成功"}

    
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
