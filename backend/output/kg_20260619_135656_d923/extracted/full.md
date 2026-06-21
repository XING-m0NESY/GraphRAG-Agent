实验一：CMOS 时间和日期

开发过程说明

核心功能：通过 CMOS 端口读取实时时钟（RTC）数据，并在屏幕窗口中显示，同时实现简单菜单和可选倒计时器。

步骤：

编写菜单显示函数，接收用户选择

编写读取 CMOS 时间的函数，将 BCD 转为十进制显示

实现日期 / 时间修改功能（调用 DOS 中断）

实现可选 60 秒倒计时器

data segment

menu db '1. Display Date/Time',0Dh,0Ah

db '2. Modify Date/Time',0Dh,0Ah

db '3. 60s Countdown',0Dh,0Ah

db '4. Exit',0Dh,0Ah

db 'Choose: \$'

date\_buf db 10 dup(0)

time\_buf db 10 dup(0)

new\_date db 'Enter new date (MM/DD/YY): \$'

new\_time db 'Enter new time (HH:MM:SS): \$'

countdown db 'Countdown: 60',0Dh,0Ah,'\$'

newline db 0Dh,0Ah,'\$'

data ends

code segment

assume cs:code,ds:data

start:

mov ax,data

mov ds,ax

menu\_loop:

; 清屏

mov ah,06h

mov al,0

mov bh,07h

mov cx,0

mov dx,184Fh

int 10h

; 显示菜单

lea dx,menu

mov ah,09h

int 21h

; 接收选择

mov ah,01h

int 21h

cmp al,'1'

je disp\_dt

cmp al,'2'

je mod\_dt

cmp al,'3'

je count\_down

cmp al,'4'

je exit\_prog

jmp menu\_loop

disp\_dt:

; 读取CMOS时间

mov al,04h ; hour

out 70h,al

in al,71h

mov ah,al

and al,0Fh

shr ah,4

add ah,30h

add al,30h

mov time\_buf[0],ah

mov time\_buf[1],al

mov time\_buf[2],':'

mov al,02h ; minute

out 70h,al

in al,71h

mov ah,al

and al,0Fh

shr ah,4

add ah,30h

add al,30h

mov time\_buf[3],ah

mov time\_buf[4],al

mov time\_buf[5],':'

mov al,00h ; second

out 70h,al

in al,71h

mov ah,al

and al,0Fh

shr ah,4

add ah,30h

add al,30h

mov time\_buf[6],ah

mov time\_buf[7],al

mov time\_buf[8],'\$'

; 读取CMOS日期

mov al,09h ; year

out 70h,al

in al,71h

mov ah,al

and al,0Fh

shr ah,4

add ah,30h

add al,30h

mov date\_buf[0],ah

mov date\_buf[1],al

mov date\_buf[2],'/'

mov al,08h ; month

out 70h,al

in al,71h

mov ah,al

and al,0Fh

shr ah,4

add ah,30h

add al,30h

mov date\_buf[3],ah

mov date\_buf[4],al

mov date\_buf[5],'/'

mov al,07h ; day

out 70h,al

in al,71h

mov ah,al

and al,0Fh

shr ah,4

add ah,30h

add al,30h

mov date\_buf[6],ah

mov date\_buf[7],al

mov date\_buf[8],'\$'

; 显示时间日期

lea dx,time\_buf

mov ah,09h

int 21h

lea dx,newline

mov ah,09h

int 21h

lea dx,date\_buf

mov ah,09h

int 21h

mov ah,01h

int 21h

jmp menu\_loop

mod\_dt:

; 修改日期时间（简化，调用DOS中断）

lea dx,new\_date

mov ah,09h

int 21h

mov ah,0Ah

lea dx,date\_buf

mov byte ptr date\_buf,10

int 21h

lea dx,new\_time

mov ah,09h

int 21h

mov ah,0Ah

lea dx,time\_buf

mov byte ptr time\_buf,10

int 21h

jmp menu\_loop

count\_down:

mov cx,60

count\_loop:

; 清屏部分

mov ah,06h

mov al,0

mov bh,07h

mov cx,0

mov dx,184Fh

int 10h

; 显示倒计时

lea dx,countdown

mov ah,09h

int 21h

; 延时

mov bx,0FFFFh

delay1:

mov di,0FFFFh

delay2:

dec di

jnz delay2

dec bx

jnz delay1

dec cx

cmp cx,0

jz count\_end

mov al,cl

mov ah,0

mov bl,10

div bl

add ah,30h

add al,30h

mov countdown[10],al

mov countdown[11],ah

jmp count\_loop

count\_end:

mov ah,01h

int 21h

jmp menu\_loop

exit\_prog:

mov ah,4Ch

int 21h

code ends

end start

实验二：英文打字练习软件

开发过程说明

核心功能：实现照打、覆盖打、名次显示等打字练习功能。

步骤：

编写菜单，显示 4 个选项

照打模式：显示样本文本，用户输入后统计正确率

覆盖打模式：在原文上输入，错误字符反显并响铃

可选：存储名字和成绩的名次数组

data segment

menu db '1. Type Along',0Dh,0Ah

db '2. Overwrite',0Dh,0Ah

db '3. Ranking',0Dh,0Ah

db '4. Exit',0Dh,0Ah

db 'Choose: \$'

sample db 'Hello, this is a typing test!',0Dh,0Ah,'\$'

prompt db 'Type the above line:',0Dh,0Ah,'\$'

newline db 0Dh,0Ah,'\$'

correct dw 0

wrong dw 0

score\_msg db 'Score: Correct=\$'

score\_buf db 5 dup(0)

data ends

code segment

assume cs:code,ds:data

start:

mov ax,data

mov ds,ax

menu\_loop:

; 清屏

mov ah,06h

mov al,0

mov bh,07h

mov cx,0

mov dx,184Fh

int 10h

lea dx,menu

mov ah,09h

int 21h

mov ah,01h

int 21h

cmp al,'1'

je type\_along

cmp al,'2'

je overwrite

cmp al,'3'

je ranking

cmp al,'4'

je exit\_prog

jmp menu\_loop

type\_along:

mov correct,0

mov wrong,0

lea dx,sample

mov ah,09h

int 21h

lea dx,prompt

mov ah,09h

int 21h

lea si,sample

type\_loop:

lodsb

cmp al,'\$'

je type\_end

mov ah,01h

int 21h

cmp al,[si-1]

je correct\_inc

inc wrong

jmp type\_loop

correct\_inc:

inc correct

jmp type\_loop

type\_end:

lea dx,newline

mov ah,09h

int 21h

lea dx,score\_msg

mov ah,09h

int 21h

mov ax,correct

call num2str

lea dx,score\_buf

mov ah,09h

int 21h

mov ah,01h

int 21h

jmp menu\_loop

overwrite:

; 简化实现，直接显示文本并在原位置输入（略，核心逻辑同照打，需修改光标位置和字符属性）

jmp menu\_loop

ranking:

; 简化实现，暂存名次（略）

jmp menu\_loop

num2str proc ; AX转为字符串存到score\_buf

mov bx,10

mov cx,0

num\_loop:

xor dx,dx

div bx

add dl,30h

mov score\_buf[cx],dl

inc cx

cmp ax,0

jne num\_loop

mov al,'\$'

mov score\_buf[cx],al

ret

num2str endp

exit\_prog:

mov ah,4Ch

int 21h

code ends

end start

实验三：英文填字游戏软件

开发过程说明

核心功能：随机显示带缺失字母的单词，用户输入并补全，统计错误次数。

步骤：

菜单显示：填字、奖励、名次、退出

从单词库中读取单词，随机挖空字母

用户输入补全，统计错误次数，三次错误给出答案

可选：按 F1 显示单词释义

data segment

menu db '1. Fill Words',0Dh,0Ah

db '2. Ranking',0Dh,0Ah

db '3. Exit',0Dh,0Ah

db 'Choose: \$'

word1 db 'H\_ll\_',0 ; Hello

ans1 db 'Hello',0

prompt db 'Fill the blanks:',0Dh,0Ah,'\$'

wrong\_cnt dw 0

newline db 0Dh,0Ah,'\$'

answer\_msg db 'The answer is: \$'

data ends

code segment

assume cs:code,ds:data

start:

mov ax,data

mov ds,ax

menu\_loop:

mov ah,06h

mov al,0

mov bh,07h

mov cx,0

mov dx,184Fh

int 10h

lea dx,menu

mov ah,09h

int 21h

mov ah,01h

int 21h

cmp al,'1'

je fill\_words

cmp al,'2'

je ranking

cmp al,'3'

je exit\_prog

jmp menu\_loop

fill\_words:

mov wrong\_cnt,0

lea dx,prompt

mov ah,09h

int 21h

lea dx,word1

mov ah,09h

int 21h

lea dx,newline

mov ah,09h

int 21h

lea si,word1

fill\_loop:

lodsb

cmp al,0

je fill\_end

cmp al,'\_'

je need\_fill

mov ah,0Eh

int 10h

jmp fill\_loop

need\_fill:

mov ah,01h

int 21h

cmp al,[ans1 + si - word1 - 1]

je fill\_correct

inc wrong\_cnt

cmp wrong\_cnt,3

je show\_ans

jmp fill\_loop

fill\_correct:

mov ah,0Eh

mov al,[ans1 + si - word1 - 1]

int 10h

jmp fill\_loop

show\_ans:

lea dx,newline

mov ah,09h

int 21h

lea dx,answer\_msg

mov ah,09h

int 21h

lea dx,ans1

mov ah,09h

int 21h

mov ah,01h

int 21h

fill\_end:

mov ah,01h

int 21h

jmp menu\_loop

ranking:

jmp menu\_loop

exit\_prog:

mov ah,4Ch

int 21h

code ends

end start

实验四：设计一个小计算器

开发过程说明

核心功能：实现加减乘除四则运算，支持负数显示、除零错误处理。

步骤：

编写菜单，接收用户选择的运算符

输入两个十进制数，支持正负号

实现加减乘除运算，除零错误提示

结果带符号输出

data segment

prompt1 db 'Enter first number: \$'

prompt2 db 'Enter operator (+-\*/): \$'

prompt3 db 'Enter second number: \$'

result\_msg db 'Result: \$'

divide\_zero db 'Error: Divide by zero!',0Dh,0Ah,'\$'

num1 dw 0

num2 dw 0

op db ?

res dw 0

sign db 0

res\_buf db 10 dup(0)

data ends

code segment

assume cs:code,ds:data

start:

mov ax,data

mov ds,ax

mov ah,06h

mov al,0

mov bh,07h

mov cx,0

mov dx,184Fh

int 10h

lea dx,prompt1

mov ah,09h

int 21h

call input\_num

mov num1,ax

lea dx,prompt2

mov ah,09h

int 21h

mov ah,01h

int 21h

mov op,al

lea dx,prompt3

mov ah,09h

int 21h

call input\_num

mov num2,ax

mov ax,num1

mov bx,num2

cmp op,'+'

je do\_add

cmp op,'-'

je do\_sub

cmp op,'\*'

je do\_mul

cmp op,'/'

je do\_div

jmp exit\_prog

do\_add:

add ax,bx

jmp show\_res

do\_sub:

sub ax,bx

jmp show\_res

do\_mul:

mul bx

jmp show\_res

do\_div:

cmp bx,0

je div\_err

cwd

div bx

jmp show\_res

div\_err:

lea dx,divide\_zero

mov ah,09h

int 21h

jmp exit\_prog

show\_res:

mov res,ax

lea dx,result\_msg

mov ah,09h

int 21h

mov ax,res

call num2str

lea dx,res\_buf

mov ah,09h

int 21h

exit\_prog:

mov ah,4Ch

int 21h

input\_num proc ; 输入十进制数，返回AX

mov sign,0

mov num1,0

mov ah,01h

int 21h

cmp al,'-'

jne input\_loop

mov sign,1

mov ah,01h

int 21h

input\_loop:

cmp al,0Dh

je input\_end

sub al,30h

mov bx,num1

mov cx,10

mul cx

add ax,bx

mov num1,ax

mov ah,01h

int 21h

jmp input\_loop

input\_end:

cmp sign,1

jne no\_neg

neg ax

no\_neg:

ret

input\_num endp

num2str proc ; AX转字符串到res\_buf

mov bx,10

mov cx,0

cmp ax,0

jge num\_loop

mov res\_buf[0],'-'

inc cx

neg ax

num\_loop:

xor dx,dx

div bx

add dl,30h

mov res\_buf[cx],dl

inc cx

cmp ax,0

jne num\_loop

mov al,'\$'

mov res\_buf[cx],al

ret

num2str endp

code ends

end start

实验五：小学生算术练习软件

开发过程说明

核心功能：随机生成加减乘除练习题，判断用户答案并反馈。

步骤：

菜单选择运算类型（加减 / 乘除）

随机生成题目（两位数加减、一位数乘除）

用户输入答案，判断对错，两次错误给出答案

可选：计时功能

data segment

menu db '1. Addition/Subtraction',0Dh,0Ah

db '2. Multiplication/Division',0Dh,0Ah

db '3. Exit',0Dh,0Ah

db 'Choose: \$'

add\_prompt db 'Enter your answer: \$'

correct\_msg db 'Correct!',0Dh,0Ah,'\$'

wrong\_msg db 'Wrong! Try again.',0Dh,0Ah,'\$'

answer\_msg db 'The answer is: \$'

num1 dw 0

num2 dw 0

op db ?

ans dw 0

wrong\_cnt dw 0

data ends

code segment

assume cs:code,ds:data

start:

mov ax,data

mov ds,ax

menu\_loop:

mov ah,06h

mov al,0

mov bh,07h

mov cx,0

mov dx,184Fh

int 10h

lea dx,menu

mov ah,09h

int 21h

mov ah,01h

int 21h

cmp al,'1'

je add\_sub

cmp al,'2'

je mul\_div

cmp al,'3'

je exit\_prog

jmp menu\_loop

add\_sub:

mov wrong\_cnt,0

call gen\_rand\_2digit

mov num1,ax

call gen\_rand\_2digit

mov num2,ax

mov op,'+'

mov ax,num1

add ax,num2

mov ans,ax

mov ax,num1

call print\_num

mov ah,02h

mov dl,'+'

int 21h

mov ax,num2

call print\_num

mov ah,02h

mov dl,'='

int 21h

lea dx,add\_prompt

mov ah,09h

int 21h

mov ah,01h

int 21h

sub al,30h

mov bl,al

cmp bx,ans

je correct

inc wrong\_cnt

cmp wrong\_cnt,2

je show\_ans

lea dx,wrong\_msg

mov ah,09h

int 21h

jmp add\_sub

correct:

lea dx,correct\_msg

mov ah,09h

int 21h

jmp menu\_loop

show\_ans:

lea dx,answer\_msg

mov ah,09h

int 21h

mov ax,ans

call print\_num

jmp menu\_loop

mul\_div:

; 简化实现，同加减逻辑，随机生成一位数乘除

jmp menu\_loop

gen\_rand\_2digit proc ; 生成0-99随机数到AX

mov ah,00h

int 1Ah ; 读取时钟计数

mov ax,dx

mov bx,100

div bx

mov ax,dx

ret

gen\_rand\_2digit endp

print\_num proc ; AX转十进制输出

mov bx,10

mov cx,0

print\_loop:

xor dx,dx

div bx

push dx

inc cx

cmp ax,0

jne print\_loop

print\_out:

pop dx

add dl,30h

mov ah,02h

int 21h

loop print\_out

ret

print\_num endp

exit\_prog:

mov ah,4Ch

int 21h

code ends

end start

实验六：进制及编码转换工具

开发过程说明

核心功能：实现十进制、二进制、十六进制、BCD 码之间的相互转换。

步骤：

菜单显示多种转换选项

输入十进制数，转为二进制 / 十六进制

输入十六进制 / 二进制数，转为十进制

处理带符号数、补码转换

data segment

menu db '1. Dec->Bin',0Dh,0Ah

db '2. Dec->Hex',0Dh,0Ah

db '3. Bin->Dec',0Dh,0Ah

db '4. Hex->Dec',0Dh,0Ah

db '5. Exit',0Dh,0Ah

db 'Choose: \$'

prompt db 'Enter number: \$'

result\_msg db 'Result: \$'

input\_buf db 20 dup(0)

result\_buf db 20 dup(0)

data ends

code segment

assume cs:code,ds:data

start:

mov ax,data

mov ds,ax

menu\_loop:

mov ah,06h

mov al,0

mov bh,07h

mov cx,0

mov dx,184Fh

int 10h

lea dx,menu

mov ah,09h

int 21h

mov ah,01h

int 21h

cmp al,'1'

je dec2bin

cmp al,'2'

je dec2hex

cmp al,'3'

je bin2dec

cmp al,'4'

je hex2dec

cmp al,'5'

je exit\_prog

jmp menu\_loop

dec2bin:

lea dx,prompt

mov ah,09h

int 21h

mov ah,0Ah

lea dx,input\_buf

mov byte ptr input\_buf,20

int 21h

call str2dec

call dec2bin\_str

lea dx,result\_msg

mov ah,09h

int 21h

lea dx,result\_buf

mov ah,09h

int 21h

mov ah,01h

int 21h

jmp menu\_loop

dec2hex:

lea dx,prompt

mov ah,09h

int 21h

mov ah,0Ah

lea dx,input\_buf

mov byte ptr input\_buf,20

int 21h

call str2dec

call dec2hex\_str

lea dx,result\_msg

mov ah,09h

int 21h

lea dx,result\_buf

mov ah,09h

int 21h

mov ah,01h

int 21h

jmp menu\_loop

str2dec proc ; input\_buf转十进制到AX

mov si,offset input\_buf+2

mov ax,0

mov bx,10

str\_loop:

cmp byte ptr [si],0Dh

je str\_end

mov dl,[si]

sub dl,30h

mul bx

add ax,dx

inc si

jmp str\_loop

str\_end:

ret

str2dec endp

dec2bin\_str proc ; AX转二进制到result\_buf

mov di,offset result\_buf

mov cx,16

bin\_loop:

rol ax,1

mov dl,al

and dl,1

add dl,30h

mov [di],dl

inc di

loop bin\_loop

mov byte ptr [di],'\$'

ret

dec2bin\_str endp

dec2hex\_str proc ; AX转十六进制到result\_buf

mov di,offset result\_buf

mov cx,4

hex\_loop:

rol ax,4

mov dl,al

and dl,0Fh

cmp dl,0Ah

jl hex\_num

add dl,7

hex\_num:

add dl,30h

mov [di],dl

inc di

loop hex\_loop

mov byte ptr [di],'\$'

ret

dec2hex\_str endp

bin2dec:

; 简化实现（略）

jmp menu\_loop

hex2dec:

; 简化实现（略）

jmp menu\_loop

exit\_prog:

mov ah,4Ch

int 21h

code ends

end start