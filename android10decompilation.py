#Zeinab El-Rewini
#University of Waterloo
#04/06/21

import os
import argparse
import glob
import subprocess
import re
import shutil 
import time
import traceback
import sys
import hashlib
import logging
import csv
from pathlib import Path
from itertools import chain
import random
import getpass


def copyFromMounted10(topLevelDir):
    print("\n ** Copying relevant files from mounted image **")

    subprocess.call("mkdir -p AllFiles/framework", shell=True)   
    subprocess.call("mkdir -p AllFiles/app", shell=True)   

#####################################################################
#Decompile framework services under framework/arm or framework/arm64  
#####################################################################
def decompileAllFrameworkServices10(fFolder, topLevelDir, toolsDir):
    print("\n ** Decompiling framework services  **")

    vdexDirsList = []

    #Step A: Attempt to decompile all vdex files that are not symbolic links
    frameworkVdexDir = fFolder + "/mountedImage/" + topLevelDir + "framework"
    vdexDirsList.append(frameworkVdexDir)

    armFolderList = sorted(glob.glob(fFolder + "/mountedImage/" + topLevelDir + "framework/arm*/"))
    if(len(armFolderList) > 0):
        fullArmFolder = armFolderList[-1]
        vdexDirsList.append(fullArmFolder)


    oatArmDirs = sorted(glob.glob(fFolder + "/mountedImage/" + topLevelDir +  "framework/oat/arm*/"))
    if(len(oatArmDirs) > 0):
        fullOatArmDir = oatArmDirs[-1] 
        vdexDirsList.append(fullOatArmDir)


    for path in vdexDirsList:
        subprocess.call("mkdir -p \"" + fFolder + "/AllFiles/framework/vdexer\"", shell=True)  
        subprocess.call("\"" +toolsDir + "/vdexExtractor/tools/deodex/run.sh\" -i \"" + path + "\" -o \"" + fFolder + "/AllFiles/framework/vdexer\"", shell=True)


        #Step B: Copy all dex files to the final output folder
        dexList = glob.glob(fFolder + "/AllFiles/framework/vdexer/vdexExtractor_deodexed/*/*.dex")
        for dex in dexList:

            dexMatcher = re.search('.*/(.*).dex', dex) 
            dexName = dexMatcher.group(1)

            vdexMatcher = re.search('.*/(.*)/.*.dex', dex) 
            vdexName = vdexMatcher.group(1)
            
            
            subprocess.call("mkdir -p \"working/framework/" + vdexName + "/" + dexName + "\"", shell=True)
            subprocess.call("java -Xmx2048m -jar \"" + toolsDir + "/baksmali/baksmali-2.5.2.jar\" disassemble \"" + dex + "\" -o \"./working/framework/" + vdexName + "/" + dexName + "\"", shell=True)
        
            
            #Step 2C: Turn each smali folder into dex using smali
            subprocess.call("java -jar \"" + toolsDir + "/baksmali/smali-2.5.2.jar\" a \"./working/framework/" + vdexName + "/" + dexName + "\" -o \"./final/framework/" + dexName + ".dex\"", shell=True)

        subprocess.call("rm -rf \"" + fFolder + "/AllFiles/framework/vdexer\"", shell=True) 
                    


    #Step C: Get dex files from all jar files not corresponding to an outputted dex file
    jarList = glob.glob(fFolder + "/mountedImage/" + topLevelDir + "framework/*jar")
    for jarFile in jarList:
        jarMatcher = re.search('.*/(.*).jar', jarFile) 
        jarName = jarMatcher.group(1)

        producedDex = glob.glob("./final/framework/" + jarName + "*dex")
        if(len(producedDex) < 1):
            subprocess.call("java -jar \"" + toolsDir + "/apktool_2.5.0.jar\" -r d \"" + jarFile + "\" -f -o ./working/framework/" + jarName + ".jar.out", shell=True)
            smali_list = glob.glob("./working/framework/" + jarName + ".jar.out/smali*/")
            
            smaliNum = 1
            for smali in smali_list:
                
                if(len(os.listdir(smali)) > 0):
                    smaliName = smali.removesuffix("/")
                    smaliName = smaliName.split("/")[-1]
                   
                    writeSmaliNum = ""
                    if(smaliNum > 1):
                        writeSmaliNum = str(smaliNum)

                    subprocess.call("java -jar \"" + toolsDir + "/baksmali/smali-2.5.2.jar\" a --api 29 " + smali + " -o \"./final/framework/" + jarName + writeSmaliNum + ".dex\"", shell=True)
                smaliNum += 1
        
######################################################################
#Decompile any APK files within folders in framework/*/ or framework/
######################################################################
def decompileFrameworkAPKs10(fFolder, topLevelDir, toolsDir):  
    print("\n ** Extracting manifest files from Framework APKs **")

    #Step 1: Get all apk files, both in framework/*/ or framework/
    inFolderAPKs = glob.glob(fFolder + "/mountedImage/" + topLevelDir + "framework/*/*apk")
    APKs = glob.glob(fFolder + "/mountedImage/" + topLevelDir + "framework/*apk")
    frameworkAPKs = inFolderAPKs + APKs

    #Step 2: Go through extract manifest file
    for apk in frameworkAPKs:
        folderMatcher = re.search('.*/(.*).apk', apk)
        folder = folderMatcher.group(1)
        
        subprocess.call("mkdir -p \"final/framework/" + folder + "\"", shell=True)
        subprocess.call("mkdir -p \"working/framework/" + folder + "/APKFile\"", shell=True)

        subprocess.call("cp \"" + apk + "\" \"./final/framework/" + folder + "/\"", shell=True)
        subprocess.call("java -jar \"" + toolsDir + "/apktool_2.5.0.jar\" -r d \"" + apk + "\" -f -o ./working/framework/" + folder + "/APKFile", shell=True)
        subprocess.call("cp \"./working/framework/" + folder + "/APKFile/AndroidManifest.xml\" \"./final/framework/" + folder + "/\"", shell=True)
        

###########################################################
#Decompile apps within app/ and priv-app/ and data-app/
#########################################################
def decompileApps10(fFolder, topLevelDir, toolsDir):
    print("\n ** Decompiling apps **")

    #Step 1: Get all apps & filter
    appPaths1 = glob.glob(fFolder + "/mountedImage/" + topLevelDir + "app/*/")
    appPaths2 = glob.glob(fFolder + "/mountedImage/" + topLevelDir + "priv-app/*/")
    appPaths3 = glob.glob(fFolder + "/mountedImage/" + topLevelDir + "data-app/*/")
    appPaths = set(chain(appPaths1, appPaths2, appPaths3))

    blackList = ["Drive", "Chrome", "YouTube", "Phonesky", "Vending", "Hangouts", "Gmail2", "Gmail", "Maps", "Duo", "Velvet", "FBServices", "FBInstaller_NS", "FBAppManager_NS", "GmsCore"]

    filteredAppPaths = [ x for x in appPaths if "Google" not in x ]
    filteredAppPaths = [ x for x in filteredAppPaths if ((x.removesuffix("/")).split("/")[-1] not in blackList)]

    #Step 2: Go through each app and make the appropriate output/working directories
    for appPath in filteredAppPaths:

        appName = (appPath.removesuffix("/")).split("/")[-1]
        subprocess.call("mkdir -p \"./working/app/" + appName + "/APKFile\"", shell=True)
        subprocess.call("mkdir -p \"./final/app/" + appName + "\"", shell=True)

        #Step 2A: Extract manifest files & dex files 
        if(os.path.isfile(fFolder + "/mountedImage/" + topLevelDir + "app/" + appName + "/" + appName + ".apk")):

            subprocess.call("cp \"" + fFolder + "/mountedImage/" + topLevelDir + "app/" + appName + "/" + appName + ".apk\" \"./final/app/" + appName + "\"", shell=True)
            subprocess.call("java -jar \"" + toolsDir + "/apktool_2.5.0.jar\" -r d \"" + fFolder + "/mountedImage/" + topLevelDir + "app/" + appName + "/" + appName + ".apk\" -f -o ./working/app/" + appName + "/APKFile", shell=True)
            subprocess.call("cp \"./working/app/" + appName + "/APKFile/AndroidManifest.xml\" \"./final/app/" + appName + "\"", shell=True)
      
            smali_list = glob.glob("./working/app/" + appName + "/APKFile/smali*/")
            
            for smali in smali_list:
                smaliName = smali.removesuffix("/")
                smaliName = smaliName.split("/")[-1]
                subprocess.call("java -jar \"" + toolsDir + "/baksmali/smali-2.5.2.jar\" a --api 29 " + smali + " -o \"./final/app/" + appName + "/" + smaliName + ".dex\"", shell=True)

            producedDex = glob.glob("./final/app/" + appName + "/*dex")
            if(len(producedDex) < 1):
                appOatArmFolders = sorted(glob.glob(fFolder + "/mountedImage/" + topLevelDir + "app/" + appName + "/oat/arm*/"))
                if(len(appOatArmFolders) > 0):
                    appOatArmFolder =  appOatArmFolders[-1]
                    armMatcher = re.search('.*/(arm.*)/', appOatArmFolder) 
                    armFolder = armMatcher.group(1)


                    #Step 2C: If there are vdex files, work with them
                    subprocess.call("\"" +toolsDir + "/vdexExtractor/tools/deodex/run.sh\" -i \"" + fFolder + "/mountedImage/" + topLevelDir +  "app/" + appName + "/oat/" + armFolder + "\" -o \"" + fFolder + "/AllFiles/app/" + appName + "/oat/" + armFolder + "\"", shell=True)
                
                    dexList = glob.glob(fFolder + "/AllFiles/app/" + appName + "/oat/" + armFolder + "/vdexExtractor_deodexed/*/*.dex")     
                    for dex in dexList:
                        dexMatcher = re.search('.*/(.*).dex', dex) 
                        dexName = dexMatcher.group(1)


                        vdexMatcher = re.search('.*/(.*)/.*.dex', dex) 
                        vdexName = vdexMatcher.group(1)

                        subprocess.call("mkdir -p \"working/app/" + appName + "/" + vdexName + "/" + dexName + "\"", shell=True)
                        subprocess.call("java -Xmx2048m -jar \"" + toolsDir + "/baksmali/baksmali-2.5.2.jar\" disassemble \"" + dex + "\" -o \"./working/app/" + appName + "/" + vdexName + "/" + dexName + "\"", shell=True)
                    
                        #Step 2F: Turn each smali folder into dex using smali
                        subprocess.call("mkdir -p \"final/app/" + appName + "\"", shell=True)
                        subprocess.call("java -jar \"" + toolsDir + "/baksmali/smali-2.5.2.jar\" a \"./working/app/" + appName + "/" + vdexName + "/" + dexName + "\" -o \"./final/app/" + appName + "/" + dexName + ".dex\"", shell=True)
                             

